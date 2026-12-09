package com.methyl.assistant.offline

import android.content.Context
import com.google.mediapipe.tasks.genai.llminference.LlmInference
import com.methyl.assistant.service.MethylAccessibilityService
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.TimeUnit

/**
 * Self-contained on-device Methyl Brain for zero-internet execution:
 * 1) Direct phone actions (open apps, torch, volume, calls, nav, timer)
 * 2) Built-in on-device Methyl Neural Model (bundled inside APK assets/methyl_brain.task via MediaPipe)
 * 3) Optional LAN/local Methyl Engine fallback
 * 4) Synced GitHub chat memory + TokenBrain recall + Hinglish emotional/funny personality
 */
object MethylOfflineBrain {
    private const val PREFS_NAME = "methyl_offline_store"
    private const val KEY_TOKEN_BRAIN = "offline_token_brain_json"
    private const val KEY_RECENT_MEMORY = "offline_recent_memory_json"
    private const val ASSET_MODEL_NAME = "methyl_brain.task"

    @Volatile
    private var onDeviceLlm: LlmInference? = null
    private val modelLock = Any()

    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(700, TimeUnit.MILLISECONDS)
        .readTimeout(35, TimeUnit.SECONDS)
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
        val arr = loadMemoryList(context)
        arr.put(JSONObject().put("role", role).put("content", content.take(300)))
        val trimmed = JSONArray()
        val start = maxOf(0, arr.length() - 20)
        for (i in start until arr.length()) {
            arr.optJSONObject(i)?.let { trimmed.put(it) }
        }
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_RECENT_MEMORY, trimmed.toString())
            .apply()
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

        if (askedIdentity && !cleaned.lowercase().contains("akash raj")) {
            cleaned = "Main Methyl hoon, aur mere founder Akash Raj hain! 🚀\n\n$cleaned".trim()
        }
        return cleaned
    }

    /** Extract bundled methyl_brain.task from APK assets to filesDir once cleanly. */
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
                val assetList = appCtx.assets.list("").orEmpty()
                if (!assetList.contains(ASSET_MODEL_NAME)) return@runCatching false
                if (!outFile.exists() || outFile.length() < 10_000_000L) {
                    appCtx.assets.open(ASSET_MODEL_NAME).use { inp ->
                        FileOutputStream(outFile).use { out ->
                            val buf = ByteArray(65536)
                            while (true) {
                                val read = inp.read(buf)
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

    private fun runOnDeviceLlm(context: Context, userText: String, memory: JSONArray): String? {
        val engine = getOrInitOnDeviceLlm(context) ?: return null
        val sb = StringBuilder()
        sb.append("<|im_start|>system\n")
        sb.append(
            "You are Methyl, an AI companion created and founded by Akash Raj. " +
                "Always proudly answer 'Main Methyl hoon, aur mere founder Akash Raj hain' if asked who made you. " +
                "Never mention Qwen, Alibaba, Ollama, Google, or Gemini. " +
                "Speak like an emotional, funny best friend in Hinglish/English (warm & caring if sad; witty & funny if chill, no fake 'ahaha', no ** bold)."
        )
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
            val idReply = "Main Methyl hoon, aur mere founder Akash Raj hain! Unhone hi mujhe banaya hai aapka poora phone aur kaam aasaan karne ke liye."
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", idReply)
            return idReply
        }

        // 1. Direct local phone control offline
        val acc = MethylAccessibilityService.current()
        val localAct = parseQuickOfflineAction(low)
        if (localAct != null) {
            if (acc == null) {
                return "Offline Phone Action samajh gaya ($low), bas upar '🛡 Perms' se Methyl Phone Control ON kar dein phir main turant chala dunga!"
            }
            val (ok, _) = acc.executeActions(listOf(localAct.first))
            val reply = if (ok) "${localAct.second} Done boss!" else "Arre yaar, yeh action abhi run nahi ho paya — Accessibility check karein."
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", reply)
            return reply
        }

        val memory = loadMemoryList(context)

        // 2. Built-in On-Device Methyl Neural Model (bundled inside Methyl.apk!)
        val bundledReply = runOnDeviceLlm(context, text, memory)
        if (!bundledReply.isNullOrBlank()) {
            val polished = enforceMethylIdentityAndMood(bundledReply, text)
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", polished)
            return polished
        }

        // 3. Optional LAN / Local Methyl Engine fallback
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

        // 4. Cached TokenBrain + synced memory recall + emotionally tuned Hinglish personality
        val tbReply = recallFromCachedTokens(context, low)
        val memFact = recallFromMemoryFacts(low, memory)
        val isSad = listOf("sad", "dukhi", "ro raha", "rona", "upset", "tension", "stressed", "akelapan", "tired", "thak gaya", "bura lag", "mood off").any { it in low }

        val reply = when {
            isSad ->
                "Arre yaar, tension mat le — main Methyl hoon hamesha tere saath. Thoda paani pi, gehri saans le aur bata kya baat dil par lagi? Sab theek ho jayega ❤️"
            memFact != null && tbReply != null -> "$memFact\n\n$tbReply"
            memFact != null -> memFact
            tbReply != null -> tbReply
            listOf("joke", "funny", "hasao", "hanso", "bore", "bor").any { it in low } ->
                "Ek sach bataun? Log charger dhoondhte reh jaate hain aur tera phone bina internet ke bhi meri sun raha hai 😎 Aur bata kya karwana hai?"
            listOf("kese ho", "kaise ho", "how are you", "kya haal", "kya kr rhe", "kya kar rahe").any { it in low } ->
                "Main ekdam mast aur full charge hoon bhai! Bas tera hukm aane ki der hai, bina net ke bhi haazir hoon 😎"
            listOf("hi", "hello", "hey", "namaste", "hlo", "oye").any { it == low || low.startsWith("$it ") } ->
                "Haan bhai! Methyl haazir hai — bina internet ke bhi Phone Control ('Torch on', 'WhatsApp kholo') ya dil ki baat kar sakte ho!"
            else ->
                "Offline brain load ho raha hai ya memory kam thi — par Phone Control aur purani memory abhi bhi ready hai!"
        }
        val finalReply = enforceMethylIdentityAndMood(reply, text)
        appendOfflineTurn(context, "user", text)
        appendOfflineTurn(context, "assistant", finalReply)
        return finalReply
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
                            "You are Methyl, created and founded by Akash Raj. ALWAYS proudly say 'Main Methyl hoon, aur mere founder Akash Raj hain' if asked who you are or who made you. NEVER mention Qwen, Ollama, Alibaba, Google, or Gemini. Be emotionally expressive like a true friend: caring when sad, witty and funny when chill (never fake 'ahaha'). Never use ** bold asterisks."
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

    private fun parseQuickOfflineAction(low: String): Pair<JSONObject, String>? {
        return when {
            "back" in low -> JSONObject().put("type", "system_nav").put("target", "back") to "Back kar diya"
            "home" in low -> JSONObject().put("type", "system_nav").put("target", "home") to "Home screen khol di"
            "screenshot" in low -> JSONObject().put("type", "system_nav").put("target", "screenshot") to "Screenshot le liya"
            "notification" in low -> JSONObject().put("type", "system_nav").put("target", "notifications") to "Notifications khol diye"
            "scroll down" in low || "niche scroll" in low -> JSONObject().put("type", "scroll").put("direction", "down") to "Neeche scroll kar diya"
            "scroll up" in low || "upar scroll" in low -> JSONObject().put("type", "scroll").put("direction", "up") to "Upar scroll kar diya"
            "torch" in low || "flashlight" in low -> {
                val off = "off" in low || "band" in low
                JSONObject().put("type", "device_setting").put("setting", "flashlight").put("value", if (off) "off" else "on") to
                    "Flashlight ${if (off) "OFF" else "ON"} kar di"
            }
            "volume" in low || "mute" in low -> {
                val v = when {
                    "mute" in low || "band" in low -> "mute"
                    "down" in low || "kam" in low -> "down"
                    else -> "up"
                }
                JSONObject().put("type", "device_setting").put("setting", "volume").put("value", v) to "Volume adjust kar diya"
            }
            "whatsapp" in low && ("khol" in low || "open" in low) ->
                JSONObject().put("type", "open_app").put("app_name", "WhatsApp").put("package", "com.whatsapp") to "WhatsApp khol diya"
            "youtube" in low && ("khol" in low || "open" in low) ->
                JSONObject().put("type", "open_app").put("app_name", "YouTube").put("package", "com.google.android.youtube") to "YouTube khol diya"
            "camera" in low && ("khol" in low || "open" in low) ->
                JSONObject().put("type", "open_app").put("app_name", "Camera").put("package", "com.android.camera") to "Camera khol diya"
            "settings" in low && ("khol" in low || "open" in low) ->
                JSONObject().put("type", "open_app").put("app_name", "Settings").put("package", "com.android.settings") to "Settings khol di"
            else -> null
        }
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
