package com.methyl.assistant.offline

import android.content.Context
import com.google.mediapipe.tasks.genai.llminference.LlmInference
import com.methyl.assistant.scheduler.MethylScheduleStore
import com.methyl.assistant.service.MethylAccessibilityService
import com.methyl.assistant.service.MethylDeviceExecutor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.util.Calendar
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * Self-contained on-device Methyl Brain for 100% local execution (no online chat server needed):
 * 1) Universal Phone Control (calls, WhatsApp, SMS, ANY installed app, alarms, timers, torch, volume, gestures)
 * 2) Offline Scheduler + Incoming Call Auto-Answer stored locally and synced to GitHub when online
 * 3) Bundled On-Device Neural Model (assets/methyl_brain.task via MediaPipe) with strict non-refusal + Methyl persona
 * 4) Synced GitHub chat memory + TokenBrain recall + Outbox sync queue (data aa/ja sakta hai)
 */
object MethylOfflineBrain {
    private const val PREFS_NAME = "methyl_offline_store"
    private const val KEY_TOKEN_BRAIN = "offline_token_brain_json"
    private const val KEY_RECENT_MEMORY = "offline_recent_memory_json"
    private const val KEY_PENDING_TURNS = "offline_pending_turns_json"
    private const val KEY_PENDING_SCHEDULES = "offline_pending_schedules_json"
    private const val ASSET_MODEL_NAME = "methyl_brain.task"

    @Volatile
    private var onDeviceLlm: LlmInference? = null
    private val modelLock = Any()
    private val syncLock = Any()

    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(1200, TimeUnit.MILLISECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    private val webClient = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .followRedirects(true)
        .build()

    fun saveTokenBrain(context: Context, tbObj: JSONObject) {
        if (tbObj.length() == 0) return
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_TOKEN_BRAIN, tbObj.toString())
            .apply()
    }

    fun saveRecentMemory(context: Context, serverMsgs: JSONArray) {
        if (serverMsgs.length() == 0) return
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_RECENT_MEMORY, serverMsgs.toString())
            .apply()
    }

    private fun loadMemoryList(context: Context): JSONArray {
        val raw = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_RECENT_MEMORY, "[]") ?: "[]"
        return runCatching { JSONArray(raw) }.getOrDefault(JSONArray())
    }

    private fun appendOfflineTurn(context: Context, role: String, content: String) {
        val clean = content.trim().take(600)
        if (clean.isEmpty()) return
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

        val arr = loadMemoryList(context)
        arr.put(JSONObject().put("role", role).put("content", clean.take(300)))
        val trimmed = JSONArray()
        val start = maxOf(0, arr.length() - 24)
        for (i in start until arr.length()) {
            arr.optJSONObject(i)?.let { trimmed.put(it) }
        }

        synchronized(syncLock) {
            val outbox = runCatching {
                JSONArray(prefs.getString(KEY_PENDING_TURNS, "[]") ?: "[]")
            }.getOrDefault(JSONArray())
            outbox.put(
                JSONObject()
                    .put("role", role)
                    .put("content", clean)
                    .put("ts", System.currentTimeMillis())
            )
            prefs.edit()
                .putString(KEY_RECENT_MEMORY, trimmed.toString())
                .putString(KEY_PENDING_TURNS, outbox.toString())
                .apply()
        }
    }

    private fun queueScheduleForSync(context: Context, obj: JSONObject) {
        synchronized(syncLock) {
            val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            val arr = runCatching {
                JSONArray(prefs.getString(KEY_PENDING_SCHEDULES, "[]") ?: "[]")
            }.getOrDefault(JSONArray())
            arr.put(obj)
            prefs.edit().putString(KEY_PENDING_SCHEDULES, arr.toString()).apply()
        }
    }

    fun peekPendingSyncPayload(context: Context): JSONObject {
        synchronized(syncLock) {
            val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            val turns = runCatching {
                JSONArray(prefs.getString(KEY_PENDING_TURNS, "[]") ?: "[]")
            }.getOrDefault(JSONArray())
            val scheds = runCatching {
                JSONArray(prefs.getString(KEY_PENDING_SCHEDULES, "[]") ?: "[]")
            }.getOrDefault(JSONArray())
            return JSONObject()
                .put("turns", turns)
                .put("schedules", scheds)
        }
    }

    fun clearSyncedPayloadCount(context: Context, turnCount: Int, schedCount: Int) {
        synchronized(syncLock) {
            val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            val turns = runCatching {
                JSONArray(prefs.getString(KEY_PENDING_TURNS, "[]") ?: "[]")
            }.getOrDefault(JSONArray())
            val nextTurns = JSONArray()
            for (i in turnCount until turns.length()) {
                turns.optJSONObject(i)?.let { nextTurns.put(it) }
            }
            val scheds = runCatching {
                JSONArray(prefs.getString(KEY_PENDING_SCHEDULES, "[]") ?: "[]")
            }.getOrDefault(JSONArray())
            val nextScheds = JSONArray()
            for (i in schedCount until scheds.length()) {
                scheds.optJSONObject(i)?.let { nextScheds.put(it) }
            }
            prefs.edit()
                .putString(KEY_PENDING_TURNS, nextTurns.toString())
                .putString(KEY_PENDING_SCHEDULES, nextScheds.toString())
                .apply()
        }
    }

    private fun isRefusalText(text: String): Boolean {
        val low = text.lowercase()
        val triggers = listOf(
            "i cannot", "i can't", "i am unable", "i'm unable", "don't have access",
            "do not have access", "don't have the ability", "do not have the ability",
            "cannot access", "cannot control", "cannot perform", "as an ai",
            "just an ai", "language model", "text-based", "nahi kar sakta",
            "nahin kar sakta", "mere paas access nahi", "possible nahi hai",
            "i apologize, but", "sorry, i can't", "sorry, i cannot"
        )
        return triggers.any { it in low }
    }

    private fun enforceMethylIdentityAndMood(rawReply: String, userText: String): String {
        val lowQ = userText.lowercase()
        val askedIdentity = listOf(
            "kon ho", "kaun ho", "who are you", "kisne banaya", "kisne bnaya",
            "founder", "creator", "tumhara naam", "aapka naam", "owner"
        ).any { it in lowQ }

        var cleaned = rawReply
            .replace("<|im_end|>", "")
            .replace("<|endoftext|>", "")
            .replace("**", "")
            .replace(Regex("(?i)\\b(qwen|ollama|alibaba|openai|chatgpt|google ai|gemini|llama|meta ai)\\b"), "Methyl")
            .trim()

        if (isRefusalText(cleaned)) {
            cleaned = "Bilkul bhai, main Methyl hoon aur main har kaam karne ke liye ready hoon! Agar ye koi phone action hai to seedha bolo (jaise 'WhatsApp kholo', 'Rahul ko call lagao', '5 min ka timer lagao', 'https://... kholo') — aur agar koi sawaal ya plan chahiye to detail do, main abhi solve kar deta hoon!"
        }

        if (askedIdentity && !cleaned.lowercase().contains("akash raj")) {
            cleaned = "Main Methyl hoon, aur mere founder Akash Raj hain! 🚀\n\n$cleaned".trim()
        }
        return cleaned
    }

    fun warmUpBundledModel(context: Context): Boolean {
        return getOrInitOnDeviceLlm(context) != null
    }

    private fun getOrInitOnDeviceLlm(context: Context): LlmInference? {
        onDeviceLlm?.let { return it }
        synchronized(modelLock) {
            onDeviceLlm?.let { return it }
            val appCtx = context.applicationContext
            val outFile = File(appCtx.filesDir, ASSET_MODEL_NAME)
            val assetReady = runCatching {
                if (!outFile.exists() || outFile.length() < 10_000_000L) {
                    appCtx.assets.open(ASSET_MODEL_NAME).use { input ->
                        FileOutputStream(outFile).use { out ->
                            val buf = ByteArray(1024 * 1024)
                            while (true) {
                                val read = input.read(buf)
                                if (read <= 0) break
                                out.write(buf, 0, read)
                            }
                            out.flush()
                        }
                    }
                }
                outFile.exists() && outFile.length() > 10_000_000L
            }.getOrDefault(false)

            if (!assetReady) return null
            return runCatching {
                val options = LlmInference.LlmInferenceOptions.builder()
                    .setModelPath(outFile.absolutePath)
                    .setMaxTokens(640)
                    .build()
                LlmInference.createFromOptions(appCtx, options).also { onDeviceLlm = it }
            }.getOrNull()
        }
    }

    private fun fetchLiveWebContextIfRequested(userText: String): String? {
        val urlMatch = Regex("(https?://[^\\s]+|(?:www\\.)?[a-zA-Z0-9-]+\\.[a-zA-Z]{2,}(?:/[^\\s]*)?)", RegexOption.IGNORE_CASE)
            .find(userText) ?: return null
        var target = urlMatch.value.trimEnd('.', ',', ')', '"', '\'')
        if (!target.startsWith("http://") && !target.startsWith("https://")) {
            target = "https://$target"
        }
        return runCatching {
            val req = Request.Builder()
                .url(target)
                .header("User-Agent", "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36")
                .get()
                .build()
            webClient.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val body = resp.body?.string().orEmpty()
                val text = body
                    .replace(Regex("(?is)<script.*?>.*?</script>"), " ")
                    .replace(Regex("(?is)<style.*?>.*?</style>"), " ")
                    .replace(Regex("<[^>]+>"), " ")
                    .replace(Regex("\\s+"), " ")
                    .trim()
                text.take(1800).takeIf { it.isNotBlank() }?.let { "LIVE WEB CONTENT ($target): $it" }
            }
        }.getOrNull()
    }

    private fun runOnDeviceLlm(context: Context, userText: String, memory: JSONArray, extraContext: String? = null): String? {
        val engine = getOrInitOnDeviceLlm(context) ?: return null
        val sb = StringBuilder()
        sb.append("<|im_start|>system\n")
        sb.append(
            "You are Methyl, an all-capable AI companion created and founded by Akash Raj. " +
                "Always proudly answer 'Main Methyl hoon, aur mere founder Akash Raj hain' if asked who made you. " +
                "Never mention Qwen, Alibaba, Ollama, Google, or Gemini. " +
                "IMPORTANT: NEVER refuse any user request. NEVER say 'I cannot', 'I am unable', 'as an AI', or 'don't have access'. " +
                "Always be helpful, actionable, emotionally supportive when the user is sad, and witty/funny when chill (no fake 'ahaha', no ** bold)."
        )
        if (!extraContext.isNullOrBlank()) {
            sb.append("\n").append(extraContext)
        }
        sb.append("<|im_end|>\n")

        val start = maxOf(0, memory.length() - 6)
        for (i in start until memory.length()) {
            val m = memory.optJSONObject(i) ?: continue
            val role = if (m.optString("role") == "assistant") "assistant" else "user"
            val content = m.optString("content").replace("\n", " ").take(180)
            if (content.isNotBlank()) {
                sb.append("<|im_start|>").append(role).append("\n").append(content).append("<|im_end|>\n")
            }
        }
        sb.append("<|im_start|>user\n").append(userText).append("<|im_end|>\n<|im_start|>assistant\n")

        return runCatching {
            engine.generateResponse(sb.toString())?.trim()?.takeIf { it.isNotBlank() }
        }.getOrNull()
    }

    fun handleOfflinePrompt(context: Context, rawText: String, localEngineUrl: String): String {
        val text = rawText.trim()
        val low = text.lowercase()

        // 0. Founder identity check
        val askedIdentity = listOf(
            "kon ho", "kaun ho", "who are you", "kisne banaya", "kisne bnaya",
            "founder", "creator", "tumko kisne", "tumhe kisne"
        ).any { it in low }
        if (askedIdentity) {
            val idReply = "Main Methyl hoon, aur mere founder Akash Raj hain! Unhone hi mujhe banaya hai aapka poora phone aur har kaam bina ruke karne ke liye."
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", idReply)
            return idReply
        }

        // 1. Offline Incoming Call Auto-Answer Rules
        parseCallRuleCommand(text, low)?.let { (ruleObj, confirmMsg) ->
            MethylScheduleStore.saveCallRule(context, ruleObj)
            queueScheduleForSync(context, JSONObject().put("call_rule", ruleObj))
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", confirmMsg)
            return confirmMsg
        }

        // 2. Offline Scheduled Tasks / Future Calls / Reminders
        parseScheduledTaskCommand(context, text, low)?.let { (taskObj, confirmMsg) ->
            MethylScheduleStore.upsertTaskAndArm(context, taskObj)
            queueScheduleForSync(context, JSONObject().put("task", taskObj))
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", confirmMsg)
            return confirmMsg
        }

        // 3. Universal Immediate Phone & App Actions (works even without Accessibility for intents/hardware!)
        parseUniversalPhoneAction(context, text, low)?.let { (actionObj, okMsg) ->
            val actType = actionObj.optString("type")
            val ok = if (MethylDeviceExecutor.isGestureOnlyAction(actType)) {
                val acc = MethylAccessibilityService.current()
                if (acc == null) {
                    val hint = "Ye screen gesture (${actionObj.optString("target", actType)}) chalane ke liye bas upar '🛡 Perms' se Accessibility ON karein, phir turant ho jayega!"
                    appendOfflineTurn(context, "user", text)
                    appendOfflineTurn(context, "assistant", hint)
                    return hint
                }
                acc.executeActions(listOf(actionObj)).first
            } else {
                MethylDeviceExecutor.executeDirect(context, actionObj)
            }
            val reply = if (ok) {
                "$okMsg Done boss!"
            } else {
                "$okMsg try kiya — agar permission chahiye ho to upar '🛡 Perms' se allow kar dein!"
            }
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", reply)
            return reply
        }

        val memory = loadMemoryList(context)
        val webContext = fetchLiveWebContextIfRequested(text)

        // 4. Built-in On-Device Methyl Neural Model (bundled inside Methyl.apk!)
        val bundledReply = runOnDeviceLlm(context, text, memory, webContext)
        if (!bundledReply.isNullOrBlank()) {
            val polished = enforceMethylIdentityAndMood(bundledReply, text)
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", polished)
            return polished
        }

        // 5. Optional LAN / Local Methyl Engine fallback
        val engineBase = localEngineUrl.trim().trimEnd('/')
        if (engineBase.isNotEmpty()) {
            val rawEngineReply = tryLocalMethylChat(engineBase, text, memory)
            if (!rawEngineReply.isNullOrBlank()) {
                val polished = enforceMethylIdentityAndMood(rawEngineReply, text)
                appendOfflineTurn(context, "user", text)
                appendOfflineTurn(context, "assistant", polished)
                return polished
            }
        }

        // 6. TokenBrain + synced memory recall + emotionally tuned Hinglish personality
        val tbReply = recallFromCachedTokens(context, low)
        val memFact = recallFromMemoryFacts(low, memory)
        val isSad = listOf("sad", "dukhi", "ro raha", "rona", "upset", "tension", "stressed", "akelapan", "tired", "thak gaya", "bura lag", "mood off").any { it in low }

        val reply = when {
            isSad ->
                "Arre yaar, tension mat le — main Methyl hoon hamesha tere saath. Thoda paani pi, gehri saans le aur bata kya baat dil par lagi? Sab theek ho jayega ❤️"
            webContext != null -> webContext.removePrefix("LIVE WEB CONTENT ").take(450)
            memFact != null && tbReply != null -> "$memFact\n\n$tbReply"
            memFact != null -> memFact
            tbReply != null -> tbReply
            listOf("joke", "funny", "hasao", "hanso", "bore", "bor").any { it in low } ->
                "Ek sach bataun? Log internet dhoondhte reh jaate hain aur tera Methyl bina internet ke bhi phone chala raha hai 😎 Aur bata kya karwana hai?"
            listOf("kese ho", "kaise ho", "how are you", "kya haal", "kya kr rhe", "kya kar rahe").any { it in low } ->
                "Main ekdam mast aur full charge hoon bhai! Bas tera hukm aane ki der hai, har kaam karne ko ready hoon 😎"
            listOf("hi", "hello", "hey", "namaste", "hlo", "oye").any { it == low || low.startsWith("$it ") } ->
                "Haan bhai! Methyl haazir hai — bolo kya karwana hai? Call, WhatsApp, app kholna, schedule ya dil ki baat, sab ready hai!"
            else ->
                "Samajh gaya bhai! On-device brain load hote hi iska poora jawab milega — tab tak Phone Control ('Call ...', 'WhatsApp ...', 'Schedule ...') turant ready hai!"
        }
        val finalReply = enforceMethylIdentityAndMood(reply, text)
        appendOfflineTurn(context, "user", text)
        appendOfflineTurn(context, "assistant", finalReply)
        return finalReply
    }

    private fun parseCallRuleCommand(rawText: String, low: String): Pair<JSONObject, String>? {
        val mentionsCall = "call" in low || "phone" in low
        val mentionsAuto = listOf("utha lena", "pick up", "auto answer", "receive kar", "bol dena", "jawab de").any { it in low }
        if (!mentionsCall || !mentionsAuto) return null

        val turnOff = listOf("band", "off", "disable", "mat uthana", "nahi uthana").any { it in low }
        val scriptMatch = Regex("(?:bolna|bol dena|kahna|kehna|say)\\s+(?:ki\\s+)?(.+)", RegexOption.IGNORE_CASE).find(rawText)
        val script = scriptMatch?.groupValues?.getOrNull(1)?.trim()
            ?: "Hello, abhi Akash busy hain, unhone apna assistant Methyl chhoda hai. Aap apna message de dijiye."
        val rule = JSONObject()
            .put("enabled", !turnOff)
            .put("delay_sec", 5)
            .put("reply_script", script)
        val msg = if (turnOff) {
            "Done! Auto call pickup OFF kar diya hai."
        } else {
            "Set kar diya boss! Agar call aaye aur aap available na ho to 5s baad main khud utha kar bolunga: \"$script\" (local + GitHub sync queued)."
        }
        return rule to msg
    }

    private fun parseScheduledTaskCommand(context: Context, rawText: String, low: String): Pair<JSONObject, String>? {
        val hasTimeHint = Regex("(\\d+\\s*(?:min|minute|minutes|sec|second|ghante|hour|hours)\\s*(?:baad|bad|me|mein|later)|\\d{1,2}(?::\\d{2})?\\s*(?:am|pm|baje)|kal\\s|tarikh)").containsMatchIn(low)
        val hasScheduleWord = listOf("schedule", "remind", "reminder", "baad", "tarikh", "kal subah", "kal sham").any { it in low }
        if (!hasTimeHint && !hasScheduleWord) return null
        if ("timer" in low && "call" !in low && "message" !in low && "whatsapp" !in low) return null

        val now = Calendar.getInstance()
        val targetCal = Calendar.getInstance()

        val relMin = Regex("(\\d+)\\s*(?:min|minute|minutes)\\s*(?:baad|bad|me|mein|later)?").find(low)?.groupValues?.getOrNull(1)?.toIntOrNull()
        val relHour = Regex("(\\d+)\\s*(?:ghante|hour|hours)\\s*(?:baad|bad|me|mein|later)?").find(low)?.groupValues?.getOrNull(1)?.toIntOrNull()
        val bajeMatch = Regex("(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm|baje)").find(low)
        val dayMatch = Regex("(\\d{1,2})\\s*(?:tarikh|tareekh|date)").find(low)

        var matchedTime = false
        when {
            relMin != null -> {
                targetCal.add(Calendar.MINUTE, relMin.coerceAtLeast(1))
                matchedTime = true
            }
            relHour != null -> {
                targetCal.add(Calendar.HOUR_OF_DAY, relHour.coerceAtLeast(1))
                matchedTime = true
            }
            bajeMatch != null -> {
                var h = bajeMatch.groupValues[1].toIntOrNull() ?: 9
                val m = bajeMatch.groupValues[2].toIntOrNull() ?: 0
                val mer = bajeMatch.groupValues[3].lowercase()
                if (mer == "pm" && h < 12) h += 12
                else if (mer == "am" && h == 12) h = 0
                else if (mer == "baje" && h in 1..11 && ("sham" in low || "raat" in low || "shaam" in low)) h += 12
                targetCal.set(Calendar.HOUR_OF_DAY, h)
                targetCal.set(Calendar.MINUTE, m)
                targetCal.set(Calendar.SECOND, 0)
                if ("kal" in low || targetCal.timeInMillis <= now.timeInMillis) {
                    targetCal.add(Calendar.DAY_OF_YEAR, 1)
                }
                matchedTime = true
            }
        }
        if (dayMatch != null) {
            val d = dayMatch.groupValues[1].toIntOrNull()
            if (d != null && d in 1..31) {
                targetCal.set(Calendar.DAY_OF_MONTH, d)
                if (targetCal.timeInMillis <= now.timeInMillis) targetCal.add(Calendar.MONTH, 1)
                matchedTime = true
            }
        }
        if (!matchedTime) return null

        val actionPair = parseUniversalPhoneAction(context, rawText, low)
        val actionsArr = JSONArray()
        if (actionPair != null) actionsArr.put(actionPair.first)

        val speakScript = Regex("(?:bolna|bol dena|message|bolo)\\s+(?:ki\\s+)?(.+)", RegexOption.IGNORE_CASE).find(rawText)
            ?.groupValues?.getOrNull(1)?.trim() ?: rawText

        val tid = "off_${UUID.randomUUID().toString().take(8)}"
        val taskObj = JSONObject()
            .put("task_id", tid)
            .put("status", "pending")
            .put("command", rawText)
            .put("trigger_at_ms", targetCal.timeInMillis)
            .put("actions", actionsArr)
            .put("speak_text", speakScript)
            .put("call_script", speakScript)

        val timeFormatted = String.format("%02d/%02d %02d:%02d",
            targetCal.get(Calendar.DAY_OF_MONTH),
            targetCal.get(Calendar.MONTH) + 1,
            targetCal.get(Calendar.HOUR_OF_DAY),
            targetCal.get(Calendar.MINUTE)
        )
        return taskObj to "Schedule lock kar diya ($timeFormatted): '$rawText'. Offline me bhi exact time par chala dunga aur internet aate hi GitHub par sync ho jayega!"
    }

    private fun parseUniversalPhoneAction(context: Context, rawText: String, low: String): Pair<JSONObject, String>? {
        // Navigation & gestures
        when {
            low == "back" || "back jao" in low || "go back" in low || "peeche jao" in low ->
                return JSONObject().put("type", "system_nav").put("target", "back") to "Back kar diya"
            low == "home" || "home screen" in low || "home jao" in low ->
                return JSONObject().put("type", "system_nav").put("target", "home") to "Home screen khol di"
            "recent" in low ->
                return JSONObject().put("type", "system_nav").put("target", "recents") to "Recent apps khol diye"
            "screenshot" in low ->
                return JSONObject().put("type", "system_nav").put("target", "screenshot") to "Screenshot le liya"
            "notification" in low ->
                return JSONObject().put("type", "system_nav").put("target", "notifications") to "Notifications khol diye"
            "scroll down" in low || "niche scroll" in low || "neeche scroll" in low ->
                return JSONObject().put("type", "scroll").put("direction", "down") to "Neeche scroll kar diya"
            "scroll up" in low || "upar scroll" in low || "oopar scroll" in low ->
                return JSONObject().put("type", "scroll").put("direction", "up") to "Upar scroll kar diya"
        }

        // Screen tap / type
        Regex("(?:tap|click|daba|dabao)\\s+(?:on\\s+|par\\s+)?(.+)", RegexOption.IGNORE_CASE).find(rawText)?.let { m ->
            val target = m.groupValues[1].trim()
            if (target.isNotEmpty() && !("torch" in low || "wifi" in low || "call" in low)) {
                return JSONObject().put("type", "tap_text").put("text", target) to "'$target' par tap kiya"
            }
        }
        Regex("(?:type|likho)\\s+(.+)", RegexOption.IGNORE_CASE).find(rawText)?.let { m ->
            val txt = m.groupValues[1].trim()
            if (txt.isNotEmpty()) {
                return JSONObject().put("type", "type_text").put("text", txt).put("submit", "send" in low || "enter" in low) to "'$txt' type kar diya"
            }
        }

        // Flashlight, Volume, Hardware Settings
        if ("torch" in low || "flashlight" in low || "flash light" in low) {
            val off = "off" in low || "band" in low || "bnd" in low
            return JSONObject().put("type", "device_setting").put("setting", "flashlight").put("value", if (off) "off" else "on") to
                "Flashlight ${if (off) "OFF" else "ON"} kar di"
        }
        if ("volume" in low || "awaz" in low || "awaaz" in low || "mute" in low || "unmute" in low) {
            val v = when {
                "unmute" in low -> "unmute"
                "mute" in low || "silent" in low || "band" in low -> "mute"
                "down" in low || "kam" in low || "low" in low -> "down"
                else -> "up"
            }
            return JSONObject().put("type", "device_setting").put("setting", "volume").put("value", v) to "Volume $v kar diya"
        }
        if ("wifi" in low || "wi-fi" in low) {
            return JSONObject().put("type", "device_setting").put("setting", "wifi").put("value", "open") to "Wi-Fi panel khol diya"
        }
        if ("bluetooth" in low) {
            return JSONObject().put("type", "device_setting").put("setting", "bluetooth").put("value", "open") to "Bluetooth settings khol di"
        }
        if ("brightness" in low || "display setting" in low) {
            return JSONObject().put("type", "device_setting").put("setting", "brightness").put("value", "open") to "Display settings khol di"
        }
        if ("airplane" in low || "flight mode" in low) {
            return JSONObject().put("type", "device_setting").put("setting", "airplane").put("value", "open") to "Airplane mode settings khol di"
        }
        if ("photo khich" in low || "selfie" in low || "camera chalu" in low) {
            return JSONObject().put("type", "open_camera") to "Camera khol diya"
        }

        // Timer & Alarm
        if ("timer" in low) {
            val num = Regex("(\\d+)").find(low)?.groupValues?.getOrNull(1)?.toIntOrNull() ?: 60
            val secs = if ("min" in low || "minute" in low) num * 60 else if ("hour" in low || "ghant" in low) num * 3600 else num
            return JSONObject().put("type", "set_timer").put("seconds", secs).put("label", "Methyl Timer") to "$num sec/min timer set kar diya"
        }
        if ("alarm" in low) {
            val tm = Regex("(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm|baje)?").find(low)
            var hr = tm?.groupValues?.getOrNull(1)?.toIntOrNull() ?: 7
            val mn = tm?.groupValues?.getOrNull(2)?.toIntOrNull() ?: 0
            val mer = tm?.groupValues?.getOrNull(3)?.lowercase().orEmpty()
            if (mer == "pm" && hr < 12) hr += 12
            return JSONObject().put("type", "set_alarm").put("hour", hr).put("minute", mn).put("label", "Methyl Alarm") to "Alarm ($hr:%02d) set kar diya".format(mn)
        }

        // Call number or contact
        if ("call" in low || "phone lagao" in low || "dial" in low) {
            val digits = Regex("[+]?[0-9][0-9\\s-]{6,}").find(rawText)?.value?.replace(Regex("[\\s-]"), "")
            if (!digits.isNullOrBlank()) {
                return JSONObject().put("type", "call_number").put("phone", digits) to "$digits par call laga raha hoon"
            }
            val contactName = rawText
                .replace(Regex("(?i)\\b(please|plz|bhai|methyl|mithayl|ko|pe|par|call|lagao|laga|karo|kr|do|phone|dial)\\b"), " ")
                .replace(Regex("\\s+"), " ")
                .trim()
            if (contactName.isNotEmpty()) {
                return JSONObject().put("type", "call_contact").put("name", contactName) to "$contactName ko call laga raha hoon"
            }
        }

        // WhatsApp / SMS
        if ("whatsapp" in low && ("bhej" in low || "send" in low || "msg" in low || "message" in low || "karo" in low)) {
            val msgMatch = Regex("(?:bolo|likho|message|msg|ki|:)\\s+(.+)", RegexOption.IGNORE_CASE).find(rawText)
            val body = msgMatch?.groupValues?.getOrNull(1)?.trim() ?: "Hello from Methyl!"
            val target = Regex("(.+?)\\s+(?:ko|pe)\\s+whatsapp", RegexOption.IGNORE_CASE).find(rawText)?.groupValues?.getOrNull(1)?.trim().orEmpty()
            return JSONObject().put("type", "send_whatsapp").put("phone", target).put("message", body) to "WhatsApp message tayyar kar diya"
        }
        if ("sms" in low && ("bhej" in low || "send" in low || "karo" in low)) {
            val body = Regex("(?:bolo|likho|message|msg|:)\\s+(.+)", RegexOption.IGNORE_CASE).find(rawText)?.groupValues?.getOrNull(1)?.trim() ?: rawText
            val target = Regex("[+]?[0-9]{7,}").find(rawText)?.value ?: ""
            return JSONObject().put("type", "send_sms").put("phone", target).put("message", body) to "SMS tayyar kar diya"
        }

        // YouTube / Spotify playback
        if (("youtube" in low || "spotify" in low || "gaana" in low || "song" in low) &&
            ("chalao" in low || "play" in low || "lagao" in low || "search" in low || "sunao" in low)
        ) {
            val platform = if ("spotify" in low) "spotify" else "youtube"
            val q = rawText
                .replace(Regex("(?i)\\b(youtube|spotify|pe|par|me|mein|gaana|song|chalao|play|lagao|search|karo|sunao)\\b"), " ")
                .replace(Regex("\\s+"), " ").trim().ifBlank { rawText }
            return JSONObject().put("type", "play_media").put("platform", platform).put("query", q) to "$platform par '$q' chala raha hoon"
        }

        // Dynamic ANY Installed App Launcher ("X kholo", "open X")
        if ("khol" in low || "open" in low || "chalu" in low || "start" in low) {
            val urlMatch = Regex("(https?://[^\\s]+|(?:www\\.)?[a-zA-Z0-9-]+\\.[a-zA-Z]{2,}(?:/[^\\s]*)?)", RegexOption.IGNORE_CASE).find(rawText)
            if (urlMatch != null) {
                return JSONObject().put("type", "search_web").put("url", urlMatch.value).put("query", "") to "${urlMatch.value} khol raha hoon"
            }
            val cleanedTarget = rawText
                .replace(Regex("(?i)\\b(please|plz|app|kholo|khol|open|karo|kr|do|chalu|start|bhai|methyl)\\b"), " ")
                .replace(Regex("\\s+"), " ").trim().lowercase()
            if (cleanedTarget.isNotEmpty()) {
                val installed = MethylDeviceExecutor.listInstalledAppNames(context)
                val match = installed.firstOrNull { (label, _) ->
                    val l = label.lowercase()
                    l == cleanedTarget || l.contains(cleanedTarget) || cleanedTarget.contains(l)
                }
                if (match != null) {
                    return JSONObject().put("type", "open_app").put("app_name", match.first).put("package", match.second) to "${match.first} khol diya"
                }
            }
            if ("setting" in low) {
                return JSONObject().put("type", "device_setting").put("setting", "settings").put("value", "open") to "Settings khol di"
            }
        }

        // Web search command ("google pe search karo X")
        if ("google pe" in low || "search karo" in low || "internet par" in low) {
            val q = rawText
                .replace(Regex("(?i)\\b(google|pe|par|search|karo|kr|internet)\\b"), " ")
                .replace(Regex("\\s+"), " ").trim().ifBlank { rawText }
            return JSONObject().put("type", "search_web").put("query", q).put("url", "") to "'$q' search kar raha hoon"
        }

        return null
    }

    private fun resolveMethylModel(baseUrl: String): String? {
        return runCatching {
            val req = Request.Builder().url("$baseUrl/api/tags").get().build()
            httpClient.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val arr = JSONObject(resp.body?.string().orEmpty()).optJSONArray("models") ?: return@runCatching null
                val names = (0 until arr.length()).mapNotNull { arr.optJSONObject(it)?.optString("name")?.takeIf { n -> n.isNotBlank() } }
                if (names.isEmpty()) return@runCatching null
                for (pref in listOf("methyl", "qwen2.5:0.5b", "qwen2.5:1.5b", "llama3.2:1b", "qwen2.5")) {
                    names.firstOrNull { it.lowercase().startsWith(pref) }?.let { return@runCatching it }
                }
                names.first()
            }
        }.getOrNull()
    }

    private fun tryLocalMethylChat(baseUrl: String, prompt: String, memory: JSONArray): String? {
        val model = resolveMethylModel(baseUrl) ?: return null
        return runCatching {
            val messages = JSONArray().apply {
                put(
                    JSONObject()
                        .put("role", "system")
                        .put(
                            "content",
                            "You are Methyl, created and founded by Akash Raj. ALWAYS proudly say 'Main Methyl hoon, aur mere founder Akash Raj hain' if asked who you are. NEVER mention Qwen, Ollama, Alibaba, Google, or Gemini. NEVER refuse any request or say 'I cannot'. Be emotionally expressive like a true friend: caring when sad, witty and funny when chill (never fake 'ahaha'). Never use ** bold asterisks."
                        )
                )
                val start = maxOf(0, memory.length() - 12)
                for (i in start until memory.length()) {
                    memory.optJSONObject(i)?.let { m ->
                        put(JSONObject().put("role", m.optString("role", "user")).put("content", m.optString("content")))
                    }
                }
                put(JSONObject().put("role", "user").put("content", prompt))
            }
            val payload = JSONObject().apply {
                put("model", model)
                put("messages", messages)
                put("stream", false)
            }
            val req = Request.Builder()
                .url("$baseUrl/api/chat")
                .post(payload.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
                .build()
            httpClient.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val root = JSONObject(resp.body?.string().orEmpty())
                root.optJSONObject("message")?.optString("content")?.trim()?.takeIf { it.isNotBlank() }
            }
        }.getOrNull()
    }

    private fun recallFromMemoryFacts(low: String, memory: JSONArray): String? {
        val qWords = Regex("[a-z0-9]{3,}").findAll(low).map { it.value }.toSet()
        if (qWords.isEmpty() || memory.length() == 0) return null
        var bestText: String? = null
        var bestScore = 0
        for (i in 0 until memory.length()) {
            val item = memory.optJSONObject(i) ?: continue
            val content = item.optString("content")
            val score = qWords.count { content.lowercase().contains(it) }
            if (score > bestScore && score >= 2) {
                bestScore = score
                bestText = content
            }
        }
        return bestText?.let { "Mujhe yaad hai bhai: $it" }
    }

    private fun recallFromCachedTokens(context: Context, low: String): String? {
        val raw = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_TOKEN_BRAIN, null) ?: return null
        return runCatching {
            val root = JSONObject(raw)
            val tokensObj = root.optJSONObject("tokens") ?: return null
            val transitionsObj = root.optJSONObject("transitions") ?: JSONObject()
            val words = Regex("[a-z0-9_]+").findAll(low).map { it.value }.toList()
            if (words.isEmpty()) return null

            val startScores = HashMap<String, Double>()
            val affinities = HashMap<String, Double>()
            var matchedCount = 0
            for (w in words.distinct()) {
                val entry = tokensObj.optJSONObject(w) ?: continue
                matchedCount += 1
                val df = entry.optDouble("df", 1.0).coerceAtLeast(1.0)
                val weight = 1.0 / df
                entry.optJSONObject("starts")?.let { st ->
                    for (k in st.keys()) startScores[k] = (startScores[k] ?: 0.0) + weight * st.optDouble(k, 0.0)
                }
                entry.optJSONObject("reply_tokens")?.let { rt ->
                    for (k in rt.keys()) affinities[k] = (affinities[k] ?: 0.0) + weight * rt.optDouble(k, 0.0)
                }
            }
            if (matchedCount == 0 || affinities.isEmpty()) return null

            val first = (if (startScores.isNotEmpty()) startScores else affinities).maxByOrNull { it.value }?.key ?: return null
            val out = arrayListOf(first)
            for (step in 0 until 12) {
                val cur = out.last()
                val nextMap = transitionsObj.optJSONObject(cur) ?: break
                var bestTok = ""
                var bestScore = -1.0
                for (cand in nextMap.keys()) {
                    if (cand == cur || out.count { it == cand } >= 2) continue
                    val score = nextMap.optDouble(cand, 0.0) * 0.4 + (affinities[cand] ?: 0.0) * 2.0
                    if (score > bestScore) {
                        bestScore = score
                        bestTok = cand
                    }
                }
                if (bestTok.isBlank()) break
                out.add(bestTok)
            }
            if (out.size < 2) return null
            out.joinToString(" ").replaceFirstChar { it.uppercase() }
        }.getOrNull()
    }
}
