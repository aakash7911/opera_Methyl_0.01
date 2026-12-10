package com.methyl.assistant.offline

import android.content.Context
import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Content
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.Message
import com.google.ai.edge.litertlm.NoRepeatNgramConfig
import com.google.ai.edge.litertlm.RepetitionPenaltyConfig
import com.google.ai.edge.litertlm.SamplerConfig
import com.google.ai.edge.litertlm.ThinkingConfig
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
import java.net.URLEncoder
import java.util.Calendar
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * 100% On-Device Methyl Brain powered by bundled multilingual Gemma3-1B-IT (.litertlm):
 * 1) Universal Phone Control + Offline Scheduler + Call Auto-Answer
 * 2) Live Web Search fallback when internet is ON & question needs fresh/external knowledge
 * 3) Fluent Hindi, Hinglish, English & 140+ languages with clean UTF-8 & zero mojibake
 * 4) Synced memory outbox (data syncs bidirectionally with server/GitHub when online)
 */
object MethylOfflineBrain {
    private const val PREFS_NAME = "methyl_offline_store"
    private const val KEY_TOKEN_BRAIN = "offline_token_brain_json"
    private const val KEY_RECENT_MEMORY = "offline_recent_memory_json"
    private const val KEY_PENDING_TURNS = "offline_pending_turns_json"
    private const val KEY_PENDING_SCHEDULES = "offline_pending_schedules_json"
    private const val ASSET_MODEL_NAME = "methyl_brain.litertlm"
    private const val ASSET_MODEL_VERSION = "qwen3_1_7b_v8"
    private const val KEY_ASSET_MODEL_VERSION = "bundled_model_version"
    private const val LEGACY_ASSET_MODEL_NAME = "methyl_brain.task"

    @Volatile
    private var llmEngine: Engine? = null
    private val modelLock = Any()
    private val syncLock = Any()

    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(1200, TimeUnit.MILLISECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    private val webClient = OkHttpClient.Builder()
        .connectTimeout(1500, TimeUnit.MILLISECONDS)
        .readTimeout(2000, TimeUnit.MILLISECONDS)
        .callTimeout(2800, TimeUnit.MILLISECONDS)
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
        val clean = content.trim().take(800)
        if (clean.isEmpty()) return
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

        val arr = loadMemoryList(context)
        arr.put(JSONObject().put("role", role).put("content", clean.take(400)))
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

    private fun isAskedIdentity(lowQ: String): Boolean {
        return listOf(
            "kon ho", "kaun ho", "who are you", "kisne banaya", "kisne bnaya",
            "founder", "creator", "tumhara naam", "aapka naam", "owner",
            "tumko kisne", "tumhe kisne", "तुम कौन", "किसने बनाया",
            "quién eres", "qui es-tu", "wer bist du", "你是谁", "あなたは誰"
        ).any { it in lowQ }
    }

    private fun isRefusalText(text: String): Boolean {
        val low = text.lowercase()
        val triggers = listOf(
            "i cannot", "i can't", "i am unable", "i'm unable", "don't have access",
            "do not have access", "don't have the ability", "do not have the ability",
            "cannot access", "cannot control", "cannot perform", "as an ai",
            "just an ai", "language model", "text-based", "nahi kar sakta",
            "nahin kar sakta", "mere paas access nahi", "possible nahi hai",
            "i apologize, but", "sorry, i can't", "sorry, i cannot",
            "मैं नहीं कर सकता", "मैं नहीं कर सकती", "no puedo", "je ne peux pas", "ich kann nicht"
        )
        return triggers.any { it in low }
    }

    private fun enforceMethylIdentityAndMood(rawReply: String, userText: String): String {
        val lowQ = userText.lowercase()
        val askedIdentity = isAskedIdentity(lowQ)

        var cleaned = rawReply
            .replace(Regex("(?is)<think>.*?</think>"), "")
            .replace("\\r\\n", "\n")
            .replace("\\n", "\n")
            .replace("\\t", " ")
            .replace("<end_of_turn>", "")
            .replace("<start_of_turn>", "")
            .replace("<|im_end|>", "")
            .replace("<|endoftext|>", "")
            .replace("**", "")
            .replace(Regex("(?i)\\b(gemma|qwen|ollama|alibaba|openai|chatgpt|google ai|google deepmind|gemini|llama|meta ai)\\b"), "Methyl")
            .replace(Regex("\n{3,}"), "\n\n")
            .trim()

        // Strip unsolicited repetitive creator mentions unless the user explicitly asked for identity
        if (!askedIdentity) {
            cleaned = cleaned
                .replace(Regex("(?i)(?:mujhe|main\\s+methyl\\s+hoon[^.\\n]*|mere\\s+founder\\s+)?akash\\s+raj(?:\\s+ne\\s+banaya\\s+hai)?[.,!]*"), "")
                .replace(Regex("\n{3,}"), "\n\n")
                .trim()
        }

        // Remove dictionary/translator artifacts like "(This means '...')" or "This means '...'"
        cleaned = cleaned
            .replace(Regex("(?i)\\s*\\((?:this means|meaning|translation|lit\\.)[^)]*\\)"), "")
            .replace(Regex("(?i)\\s*This means\\s*['\"][^'\"]*['\"][.,!]*"), "")
            .replace(Regex("\n{3,}"), "\n\n")
            .trim()
        if (cleaned.length >= 2 && cleaned.startsWith("\"") && cleaned.endsWith("\"")) {
            cleaned = cleaned.substring(1, cleaned.length - 1).trim()
        }

        if (isRefusalText(cleaned) || cleaned.isBlank()) {
            cleaned = "Haan bilkul! Bolo kya karna ya jaanna hai — seedha sawaal ya command likho (jaise 'Torch on', 'WhatsApp kholo', ya koi bhi sawal), main abhi help karta hoon."
        }

        if (askedIdentity && !cleaned.lowercase().contains("akash raj")) {
            cleaned = "Main Methyl hoon, aur mere founder Akash Raj hain!\n\n$cleaned".trim()
        }
        return cleaned
    }

    /** Extract bundled methyl_brain.litertlm from APK assets to filesDir once cleanly. */
    fun warmUpBundledModel(context: Context): Boolean {
        return getOrInitEngine(context) != null
    }

    private fun getOrInitEngine(context: Context): Engine? {
        llmEngine?.let { if (it.isInitialized()) return it }
        synchronized(modelLock) {
            llmEngine?.let { if (it.isInitialized()) return it }
            val appCtx = context.applicationContext
            // Clean up legacy Qwen .task file if present from older installs
            runCatching {
                val legacy = File(appCtx.filesDir, LEGACY_ASSET_MODEL_NAME)
                if (legacy.exists()) legacy.delete()
            }

            val outFile = File(appCtx.filesDir, ASSET_MODEL_NAME)
            val prefs = appCtx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            val needsExtract = prefs.getString(KEY_ASSET_MODEL_VERSION, "") != ASSET_MODEL_VERSION ||
                !outFile.exists() || outFile.length() < 10_000_000L
            val assetReady = runCatching {
                if (needsExtract) {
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
                    prefs.edit().putString(KEY_ASSET_MODEL_VERSION, ASSET_MODEL_VERSION).apply()
                }
                outFile.exists() && outFile.length() > 10_000_000L
            }.getOrDefault(false)

            if (!assetReady) return null
            return runCatching {
                val config = EngineConfig(
                    modelPath = outFile.absolutePath,
                    backend = Backend.CPU(),
                    maxNumTokens = 2048
                )
                Engine(config).also {
                    it.initialize()
                    llmEngine = it
                }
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
                text.take(1800).takeIf { it.isNotBlank() }?.let { "LIVE WEBSITE DATA ($target): $it" }
            }
        }.getOrNull()
    }

    private fun detectWikiLang(text: String): String {
        for (ch in text) {
            when (ch.code) {
                in 0x0900..0x097F -> return "hi"
                in 0x0980..0x09FF -> return "bn"
                in 0x0A00..0x0A7F -> return "pa"
                in 0x0A80..0x0AFF -> return "gu"
                in 0x0B80..0x0BFF -> return "ta"
                in 0x0C00..0x0C7F -> return "te"
                in 0x0C80..0x0CFF -> return "kn"
                in 0x0D00..0x0D7F -> return "ml"
                in 0x0600..0x06FF -> return "ar"
                in 0x0400..0x04FF -> return "ru"
                in 0x0E00..0x0E7F -> return "th"
                in 0x3040..0x30FF -> return "ja"
                in 0xAC00..0xD7AF -> return "ko"
                in 0x4E00..0x9FFF -> return "zh"
            }
        }
        val low = " ${text.lowercase()} "
        return when {
            listOf(" qué ", " cómo ", " para ", " español", " quién ").any { it in low } -> "es"
            listOf(" quel ", " comment ", " pour ", " français", " qui ").any { it in low } -> "fr"
            listOf(" wie ", " was ", " deutsch", " warum ").any { it in low } -> "de"
            else -> "en"
        }
    }

    private fun shouldSearchWebForQuestion(userText: String): Boolean {
        val low = userText.lowercase().trim()
        if (low.length < 4 || isAskedIdentity(low)) return false
        val greetings = setOf("hi", "hello", "hey", "hlo", "oye", "namaste", "नमस्ते", "salam", "hola", "bonjour", "kese ho", "kaise ho", "how are you", "thanks", "ok", "bye")
        if (low in greetings) return false
        val searchHints = listOf(
            "search", "google", "online", "internet", "weather", "mausam", "temperature",
            "news", "khabar", "price", "rate", "cost", "score", "match", "winner", "live",
            "today", "aaj", "current", "latest", "2025", "2026", "who is", "prime minister",
            "president", "chief minister", "kya hai", "kaise", "how to", "what is",
            "capital", "राजधानी", "রাজধানী", "தலைநகரம்", "عاصمة", "首都"
        )
        return searchHints.any { it in low }
    }

    private fun decodeHtmlEntities(s: String): String = s
        .replace("&amp;", "&")
        .replace("&quot;", "\"")
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&nbsp;", " ")

    private fun searchOnlineContextIfAvailable(userText: String): String? {
        if (!shouldSearchWebForQuestion(userText)) return null
        val qEncoded = URLEncoder.encode(userText.take(180), "UTF-8")
        val snippets = ArrayList<String>()

        // 1. DuckDuckGo JSON Instant Answer API (open HTTP 200 JSON, zero bot challenge)
        runCatching {
            val ddgApi = "https://api.duckduckgo.com/?q=$qEncoded&format=json&no_html=1&skip_disambig=1"
            val req = Request.Builder()
                .url(ddgApi)
                .header("User-Agent", "MethylAndroid/7.0")
                .get()
                .build()
            webClient.newCall(req).execute().use { resp ->
                if (resp.isSuccessful) {
                    val obj = JSONObject(resp.body?.string().orEmpty())
                    val ans = obj.optString("Answer").trim()
                    val abs = obj.optString("AbstractText").trim()
                    val def = obj.optString("Definition").trim()
                    if (ans.isNotBlank()) snippets.add(ans)
                    if (abs.isNotBlank()) snippets.add(abs.take(350))
                    if (def.isNotBlank() && abs.isBlank()) snippets.add(def.take(300))
                    if (snippets.isEmpty()) {
                        val rel = obj.optJSONArray("RelatedTopics")
                        if (rel != null) {
                            for (i in 0 until minOf(3, rel.length())) {
                                val t = rel.optJSONObject(i)?.optString("Text")?.trim().orEmpty()
                                if (t.length > 20) snippets.add(t.take(220))
                            }
                        }
                    }
                }
            }
        }

        // 2. Multilingual Wikipedia search API fallback (works across bn, hi, ta, ar, ja, es, fr, en, etc.)
        if (snippets.isEmpty()) {
            val wikiLang = detectWikiLang(userText)
            for (lang in listOf(wikiLang, "en").distinct()) {
                if (snippets.isNotEmpty()) break
                runCatching {
                    val wikiUrl = "https://$lang.wikipedia.org/w/api.php?action=query&list=search&srsearch=$qEncoded&utf8=&format=json&srlimit=2"
                    val req = Request.Builder()
                        .url(wikiUrl)
                        .header("User-Agent", "MethylAndroid/7.0")
                        .get()
                        .build()
                    webClient.newCall(req).execute().use { resp ->
                        if (resp.isSuccessful) {
                            val root = JSONObject(resp.body?.string().orEmpty())
                            val hits = root.optJSONObject("query")?.optJSONArray("search")
                            if (hits != null) {
                                for (i in 0 until hits.length()) {
                                    val h = hits.optJSONObject(i) ?: continue
                                    val title = h.optString("title").trim()
                                    val snip = decodeHtmlEntities(
                                        h.optString("snippet").replace(Regex("<[^>]+>"), " ").replace(Regex("\\s+"), " ").trim()
                                    )
                                    if (snip.isNotBlank()) snippets.add("$title: $snip")
                                }
                            }
                        }
                    }
                }
            }
        }

        if (snippets.isEmpty()) return null
        return "WEB REFERENCE FACTS (use to give an accurate answer in user's language):\n" +
            snippets.joinToString("\n- ", prefix = "- ").take(650)
    }

    private val hinglishSlangMap = mapOf(
        "mtlb" to "matlab", "mtl" to "matlab",
        "krr" to "kar", "kr" to "kar", "krna" to "karna", "krrna" to "karna", "krte" to "karte", "krrte" to "karte",
        "skte" to "sakte", "skta" to "sakta", "skti" to "sakti",
        "orr" to "aur", "or" to "aur",
        "btao" to "batao", "bta" to "bata", "btau" to "bataun",
        "smj" to "samajh", "smjh" to "samajh", "smjha" to "samjha", "smjhe" to "samjhe",
        "svdo" to "shabdo", "sabdo" to "shabdo",
        "nhi" to "nahi", "nh" to "nahi", "n" to "na",
        "chye" to "chahiye", "chyiye" to "chahiye", "chaheye" to "chahiye",
        "yr" to "yaar", "bro" to "bhai",
        "he" to "hai", "h" to "hai", "hu" to "hoon", "hun" to "hoon",
        "tm" to "tum", "tuje" to "tujhe", "mjhe" to "mujhe", "mje" to "mujhe", "me" to "main",
        "kese" to "kaise", "kha" to "kahan", "kb" to "kab", "kiyo" to "kyun", "kyu" to "kyun", "kyn" to "kyun",
        "kiya" to "kya", "sb" to "sab", "sbhi" to "sabhi",
        "bt" to "baat", "bat" to "baat",
        "thik" to "theek", "mst" to "mast", "acha" to "accha", "achha" to "accha",
        "kon" to "kaun", "trrike" to "tareeke", "trh" to "tarah",
        "rha" to "raha", "rhe" to "rahe", "rhi" to "rahi",
        "gya" to "gaya", "gyi" to "gayi", "gye" to "gaye",
        "hlo" to "hello", "plz" to "please", "pls" to "please",
        "ab" to "ab", "kuch" to "kuch", "bhi" to "bhi",
        "jese" to "jaise", "wese" to "waise", "ise" to "isey",
        "vo" to "woh", "ye" to "yeh", "ap" to "aap", "apko" to "aapko",
        "bger" to "wagairah", "bgera" to "wagairah"
    )

    private fun normalizeHinglishForModel(text: String): String {
        val tokenRegex = Regex("[a-zA-Z]+|[^a-zA-Z]+")
        return tokenRegex.findAll(text).joinToString("") { m ->
            val w = m.value
            val low = w.lowercase()
            hinglishSlangMap[low] ?: w
        }.replace(Regex("\\s+"), " ").trim()
    }

    private fun detectScriptGroup(text: String): String {
        // Check Kana/Hangul BEFORE CJK Kanji so Japanese ("日本の...") is never misclassified as Chinese
        if (text.any { it.code in 0x3040..0x30FF }) return "ja"
        if (text.any { it.code in 0xAC00..0xD7AF }) return "ko"
        for (ch in text) {
            when (ch.code) {
                in 0x0980..0x09FF -> return "bn"
                in 0x0A00..0x0A7F -> return "pa"
                in 0x0A80..0x0AFF -> return "gu"
                in 0x0B80..0x0BFF -> return "ta"
                in 0x0C00..0x0C7F -> return "te"
                in 0x0C80..0x0CFF -> return "kn"
                in 0x0D00..0x0D7F -> return "ml"
                in 0x0900..0x097F -> return "hi"
                in 0x0600..0x06FF -> return "ar"
                in 0x0400..0x04FF -> return "ru"
                in 0x0E00..0x0E7F -> return "th"
                in 0x4E00..0x9FFF -> return "zh"
            }
        }
        val words = text.lowercase().split(Regex("[^a-z]+")).filter { it.isNotEmpty() }.toSet()
        val hinglishWords = setOf(
            "kya", "kiya", "kaise", "kese", "karo", "karna", "krna", "krr", "kr", "kar", "karte",
            "sakte", "skte", "sakta", "skta", "chahiye", "chyiye", "chye", "jaye", "hai", "he", "hain",
            "hoga", "batao", "btao", "bta", "bhai", "yaar", "yr", "nahi", "nhi", "mujhe", "mjhe",
            "mera", "meri", "mtlb", "matlab", "tum", "tm", "aap", "ap", "agar", "ager", "toh",
            "aur", "orr", "samajh", "smj", "smjh", "ho", "raha", "rha", "rhi", "rhe", "hun", "hoon",
            "bat", "baat", "kon", "kaun", "kha", "kahan", "kab", "kb", "kyun", "kyu", "kiyo",
            "mst", "mast", "thik", "theek", "accha", "acha", "svdo", "shabdo", "tareeke", "trrike"
        )
        if (words.any { it in hinglishWords }) return "hinglish"
        return "latin"
    }

    private fun scriptDirective(group: String): String = when (group) {
        "bn" -> "Reply naturally in Bengali script (বাংলা)."
        "pa" -> "Reply naturally in Punjabi Gurmukhi script (ਪੰਜਾਬੀ)."
        "gu" -> "Reply naturally in Gujarati script (ગુજરાતી)."
        "ta" -> "Reply naturally in Tamil script (தமிழ்)."
        "te" -> "Reply naturally in Telugu script (తెలుగు)."
        "kn" -> "Reply naturally in Kannada script (ಕನ್ನಡ)."
        "ml" -> "Reply naturally in Malayalam script (മലയാളം)."
        "hi" -> "Reply concisely in clean Hindi Devanagari script (हिन्दी)."
        "ar" -> "Reply concisely in Arabic script (العربية)."
        "ru" -> "Reply concisely in Russian (Русский)."
        "th" -> "Reply concisely in Thai (ภาษาไทย)."
        "ja" -> "Reply concisely in Japanese (日本語)."
        "ko" -> "Reply concisely in Korean (한국어)."
        "zh" -> "Reply concisely in Chinese (中文)."
        "hinglish" -> "The user asked in Hindi-English (Hinglish). Understand the question accurately and reply ONLY in clear, natural English (2-4 short helpful sentences or bullet steps). NEVER try to write broken Romanized Hindi words."
        else -> "Reply concisely and naturally in the EXACT same language as the user's message. Never translate the user's message."
    }

    private fun buildHistoryMessages(memory: JSONArray, currentScriptGroup: String): List<Message> {
        if (currentScriptGroup == "hinglish") {
            // Keep general Hinglish LLM turns isolated from canned Hinglish chat strings so small models don't mimic broken Romanized Hindi
            return emptyList()
        }
        val rawTurns = ArrayList<Pair<String, String>>()
        val start = maxOf(0, memory.length() - 4)
        for (i in start until memory.length()) {
            val m = memory.optJSONObject(i) ?: continue
            val role = if (m.optString("role") == "assistant") "model" else "user"
            val content = m.optString("content").replace("\n", " ").trim().take(240)
            if (content.isNotBlank() && detectScriptGroup(content) == currentScriptGroup) {
                rawTurns.add(role to content)
            }
        }
        // Gemma conversations expect alternating user -> model pairs starting with user and ending with model
        while (rawTurns.isNotEmpty() && rawTurns.first().first != "user") {
            rawTurns.removeAt(0)
        }
        val cleanList = ArrayList<Message>()
        var expectUser = true
        for ((role, content) in rawTurns) {
            if (expectUser && role == "user") {
                cleanList.add(Message.user(content))
                expectUser = false
            } else if (!expectUser && role == "model") {
                cleanList.add(Message.model(content))
                expectUser = true
            }
        }
        // If trailing item is an unmatched user turn, drop it so next sendMessage(userText) stays balanced
        if (!expectUser && cleanList.isNotEmpty()) {
            cleanList.removeAt(cleanList.lastIndex)
        }
        return cleanList
    }

    private fun runOnDeviceLlm(context: Context, userText: String, memory: JSONArray, extraContext: String? = null): String? {
        val engine = getOrInitEngine(context) ?: return null
        val scriptGroup = detectScriptGroup(userText)
        val langRule = scriptDirective(scriptGroup)
        val rawNormalized = if (scriptGroup == "hinglish") normalizeHinglishForModel(userText) else userText
        val modelInput = if (scriptGroup == "hinglish") {
            "User question (Hinglish): $rawNormalized\nReply clearly in clean simple English only. /no_think"
        } else {
            "$rawNormalized /no_think"
        }
        val sysText = buildString {
            append(
                "You are Methyl, a smart, accurate, friendly AI assistant. " +
                    "$langRule " +
                    "Answer accurately and directly in 2 to 4 short sentences or steps. Never quote or translate the prompt."
            )
            if (!extraContext.isNullOrBlank()) {
                append("\n\n").append(extraContext)
            }
        }

        val initialMsgs = buildHistoryMessages(memory, scriptGroup)
        val cfg = ConversationConfig(
            systemInstruction = Contents.of(sysText),
            initialMessages = initialMsgs,
            samplerConfig = SamplerConfig(topK = 20, topP = 0.85, temperature = 0.3),
            extraContext = mapOf("enable_thinking" to false),
            maxOutputToken = 128,
            thinkingConfig = ThinkingConfig(false)
        )

        return runCatching {
            engine.createConversation(cfg).use { conv ->
                val replyMsg = if (scriptGroup == "latin" || scriptGroup == "hinglish") {
                    conv.sendMessage(
                        text = modelInput,
                        repetitionPenaltyConfig = RepetitionPenaltyConfig(repetitionPenalty = 1.12f),
                        noRepeatNgramConfig = NoRepeatNgramConfig(noRepeatNgramSize = 4),
                        thinkingConfig = ThinkingConfig(false)
                    )
                } else {
                    conv.sendMessage(
                        text = modelInput,
                        thinkingConfig = ThinkingConfig(false)
                    )
                }
                val extracted = replyMsg.contents.contents
                    .filterIsInstance<Content.Text>()
                    .joinToString("") { it.text }
                    .trim()
                extracted.ifBlank { replyMsg.toString().trim() }.takeIf { it.isNotBlank() }
            }
        }.getOrNull()
    }

    fun handleOfflinePrompt(context: Context, rawText: String, localEngineUrl: String): String {
        val text = rawText.trim()
        val low = text.lowercase()

        // 0. Founder identity check (ONLY triggers when user explicitly asks who Methyl/creator is!)
        if (isAskedIdentity(low)) {
            val idReply = "Main Methyl hoon, aur mere founder Akash Raj hain."
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", idReply)
            return idReply
        }

        // 0.5 Natural conversational Hinglish/English handling for casual chat, capabilities, & feedback
        handleCasualConversationalIntent(context, text, low)?.let { convReply ->
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", convReply)
            return convReply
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

        // 3. Universal Immediate Phone & App Actions
        parseUniversalPhoneAction(context, text, low)?.let { (actionObj, okMsg) ->
            val actType = actionObj.optString("type")
            val ok = if (MethylDeviceExecutor.isGestureOnlyAction(actType)) {
                val acc = MethylAccessibilityService.current()
                if (acc == null) {
                    val hint = "Ye screen action (${actionObj.optString("target", actType)}) chalane ke liye upar 'Perms' me Accessibility ON karein."
                    appendOfflineTurn(context, "user", text)
                    appendOfflineTurn(context, "assistant", hint)
                    return hint
                }
                acc.executeActions(listOf(actionObj)).first
            } else {
                MethylDeviceExecutor.executeDirect(context, actionObj)
            }
            val reply = if (ok) {
                "$okMsg — ho gaya!"
            } else {
                "$okMsg try kiya — agar permission chahiye ho to upar 'Perms' se allow kar dein."
            }
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", reply)
            return reply
        }

        val memory = loadMemoryList(context)
        val liveContext = fetchLiveWebContextIfRequested(text) ?: searchOnlineContextIfAvailable(text)

        // 4. Built-in On-Device Multilingual Gemma3-1B-IT Neural Model (100% local AI!)
        val bundledReply = runOnDeviceLlm(context, text, memory, liveContext)
        if (!bundledReply.isNullOrBlank()) {
            val polished = enforceMethylIdentityAndMood(bundledReply, text)
            appendOfflineTurn(context, "user", text)
            appendOfflineTurn(context, "assistant", polished)
            return polished
        }

        // 5. Optional LAN Local Engine fallback (if user configured local Wi-Fi server)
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

        // 6. Online Search snippet / Memory fallback if model is still warming up
        val tbReply = recallFromCachedTokens(context, low)
        val memFact = recallFromMemoryFacts(low, memory)
        val isSad = listOf("sad", "dukhi", "ro raha", "rona", "upset", "tension", "stressed", "akelapan", "tired", "thak gaya", "bura lag", "mood off").any { it in low }

        val reply = when {
            isSad ->
                "Tension mat lo, main saath hoon. Batao kya baat hai, milkar solve karte hain."
            liveContext != null -> liveContext.substringAfter(":\n").substringAfter(": ").take(500)
            memFact != null && tbReply != null -> "$memFact\n\n$tbReply"
            memFact != null -> memFact
            tbReply != null -> tbReply
            listOf("kese ho", "kaise ho", "how are you", "kya haal").any { it in low } ->
                "Main ekdam badhiya hoon! Aap batao, kya help karun?"
            listOf("hi", "hello", "hey", "namaste", "hlo", "oye").any { it == low || low.startsWith("$it ") } ->
                "Hello! Bolo kya kaam hai ya kya jaanna hai?"
            else ->
                "Model abhi load ho raha hai, ek second baad dubara bhejo — ya Phone Control ('Torch on', 'Call ...') turant try kar sakte ho!"
        }
        val finalReply = enforceMethylIdentityAndMood(reply, text)
        appendOfflineTurn(context, "user", text)
        appendOfflineTurn(context, "assistant", finalReply)
        return finalReply
    }

    private fun handleCasualConversationalIntent(context: Context, rawText: String, low: String): String? {
        val norm = normalizeHinglishForModel(low).lowercase().trim().trimEnd('?', '!', '.')
        val capabilityPhrases = listOf(
            "kya kar sakte", "kya kya kar", "what can you do", "kya kaam kar", "tumse kya hoga",
            "kya help kar sakte", "tu kya kar sakta"
        )
        if (capabilityPhrases.any { it in norm }) {
            return "Main aapke phone aur roz ke kaamon me kaafi kuch kar sakta hoon:\n" +
                "- Phone Control: 'Set alarm 9pm', '5 min ka timer lagao', 'Torch on', 'WhatsApp kholo', ya kisi ko Call lagana.\n" +
                "- Offline Schedules: Time bata kar call ya reminder set karwana.\n" +
                "- Har Bhasha me Chat & Madad: Hindi, Hinglish, English ya kisi bhi language me sawal poochna, ideas lena ya baat karna."
        }
        val casualMap = mapOf(
            setOf("aur batao", "aur sunao", "batao", "sunao", "aur kya") to
                "Sab badhiya chal raha hai bhai! Aap batao, aaj kya scene hai — koi kaam karwana hai ya bas chill baat karni hai?",
            setOf("kaise ho", "kya haal", "kya haal hai", "how are you", "sab theek") to
                "Main ekdam mast hoon! Aap kaise ho? Bolo kya help karun?",
            setOf("kya", "kya hua", "kya hai", "kiya kya") to
                "Haan bolo bhai! Kya poochna ya karwana chahte ho?",
            setOf("hi", "hello", "hey", "namaste", "oye", "hlo") to
                "Hello! Bolo kya kaam hai ya kis baare me baat karni hai?",
            setOf("thanks", "thank you", "shukriya", "dhanyawad", "thnx") to
                "Welcome bhai! Jab bhi zaroorat ho bas bol dena.",
            setOf("ok", "okay", "theek hai", "sahi hai", "achha", "badhiya") to
                "Done! Aur kuch karwana ho to batao."
        )
        for ((triggers, reply) in casualMap) {
            if (norm in triggers) return reply
        }
        if (("samajh" in norm && ("nahi" in norm || "na" in norm)) ||
            ("baat karna" in norm && "nahi" in norm)
        ) {
            return "Sorry bhai, pehle words theek se pakad nahi paya tha — ab main aapki casual Hinglish aur har bhasha clearly samajh raha hoon! Dubara bolo kya poochna ya karwana hai?"
        }
        return null
    }

    private fun parseCallRuleCommand(rawText: String, low: String): Pair<JSONObject, String>? {
        val mentionsCall = "call" in low || "phone" in low
        val mentionsAuto = listOf("utha lena", "pick up", "auto answer", "receive kar", "bol dena", "jawab de").any { it in low }
        if (!mentionsCall || !mentionsAuto) return null

        val turnOff = listOf("band", "off", "disable", "mat uthana", "nahi uthana").any { it in low }
        val scriptMatch = Regex("(?:bolna|bol dena|kahna|kehna|say)\\s+(?:ki\\s+)?(.+)", RegexOption.IGNORE_CASE).find(rawText)
        val script = scriptMatch?.groupValues?.getOrNull(1)?.trim()
            ?: "Hello, abhi woh busy hain, aap apna message de dijiye."
        val rule = JSONObject()
            .put("enabled", !turnOff)
            .put("delay_sec", 5)
            .put("reply_script", script)
        val msg = if (turnOff) {
            "Auto call pickup OFF kar diya."
        } else {
            "Set kar diya! Call aane par 5 second baad main receive karke bolunga: \"$script\"."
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

        val timeFormatted = String.format(
            "%02d/%02d %02d:%02d",
            targetCal.get(Calendar.DAY_OF_MONTH),
            targetCal.get(Calendar.MONTH) + 1,
            targetCal.get(Calendar.HOUR_OF_DAY),
            targetCal.get(Calendar.MINUTE)
        )
        return taskObj to "Schedule set ho gaya ($timeFormatted): '$rawText'. Offline me bhi exact time par run ho jayega."
    }

    private fun parseUniversalPhoneAction(context: Context, rawText: String, low: String): Pair<JSONObject, String>? {
        when {
            low == "back" || "back jao" in low || "go back" in low || "peeche jao" in low ->
                return JSONObject().put("type", "system_nav").put("target", "back") to "Back kar diya"
            low == "home" || "home screen" in low || "home jao" in low ->
                return JSONObject().put("type", "system_nav").put("target", "home") to "Home screen khol di"
            low == "recents" || "recent apps" in low ->
                return JSONObject().put("type", "system_nav").put("target", "recents") to "Recent apps khol diye"
            low == "screenshot" || "screenshot lo" in low || "take screenshot" in low ->
                return JSONObject().put("type", "system_nav").put("target", "screenshot") to "Screenshot le liya"
            low == "notifications" || "notification kholo" in low ->
                return JSONObject().put("type", "system_nav").put("target", "notifications") to "Notifications khol diye"
            "scroll down" in low || "niche scroll" in low || "neeche scroll" in low ->
                return JSONObject().put("type", "scroll").put("direction", "down") to "Neeche scroll kar diya"
            "scroll up" in low || "upar scroll" in low || "oopar scroll" in low ->
                return JSONObject().put("type", "scroll").put("direction", "up") to "Upar scroll kar diya"
        }

        Regex("^(?:tap|click|daba|dabao)\\s+(?:on\\s+|par\\s+)?(.+)", RegexOption.IGNORE_CASE).find(rawText)?.let { m ->
            val target = m.groupValues[1].trim()
            if (target.isNotEmpty() && !("torch" in low || "wifi" in low || "call" in low)) {
                return JSONObject().put("type", "tap_text").put("text", target) to "'$target' par tap kiya"
            }
        }
        Regex("^(?:type|likho)\\s+(.+)", RegexOption.IGNORE_CASE).find(rawText)?.let { m ->
            val txt = m.groupValues[1].trim()
            if (txt.isNotEmpty()) {
                return JSONObject().put("type", "type_text").put("text", txt).put("submit", "send" in low || "enter" in low) to "'$txt' type kar diya"
            }
        }

        if ("torch" in low || "flashlight" in low || "flash light" in low) {
            val off = "off" in low || "band" in low || "bnd" in low
            return JSONObject().put("type", "device_setting").put("setting", "flashlight").put("value", if (off) "off" else "on") to
                "Flashlight ${if (off) "OFF" else "ON"} kar di"
        }
        if ("volume" in low || "awaz" in low || "awaaz" in low || low == "mute" || low == "unmute") {
            val v = when {
                "unmute" in low -> "unmute"
                "mute" in low || "silent" in low || "band" in low -> "mute"
                "down" in low || "kam" in low || "low" in low -> "down"
                else -> "up"
            }
            return JSONObject().put("type", "device_setting").put("setting", "volume").put("value", v) to "Volume $v kar diya"
        }
        if (("wifi" in low || "wi-fi" in low) && ("khol" in low || "open" in low || "on" in low || "off" in low || "setting" in low)) {
            return JSONObject().put("type", "device_setting").put("setting", "wifi").put("value", "open") to "Wi-Fi panel khol diya"
        }
        if ("bluetooth" in low && ("khol" in low || "open" in low || "on" in low || "off" in low || "setting" in low)) {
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

        if ("timer" in low && Regex("\\d+").containsMatchIn(low)) {
            val num = Regex("(\\d+)").find(low)?.groupValues?.getOrNull(1)?.toIntOrNull() ?: 60
            val secs = if ("min" in low || "minute" in low) num * 60 else if ("hour" in low || "ghant" in low) num * 3600 else num
            return JSONObject().put("type", "set_timer").put("seconds", secs).put("label", "Methyl Timer") to "$num sec/min timer set kar diya"
        }
        if ("alarm" in low && Regex("\\d+").containsMatchIn(low)) {
            val tm = Regex("(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm|pn|baje)?").find(low)
            var hr = tm?.groupValues?.getOrNull(1)?.toIntOrNull() ?: 7
            val mn = tm?.groupValues?.getOrNull(2)?.toIntOrNull() ?: 0
            val mer = tm?.groupValues?.getOrNull(3)?.lowercase().orEmpty()
            if ((mer == "pm" || mer == "pn" || "raat" in low || "sham" in low || "evening" in low || "night" in low) && hr < 12) {
                hr += 12
            } else if (mer == "am" && hr == 12) {
                hr = 0
            }
            return JSONObject().put("type", "set_alarm").put("hour", hr).put("minute", mn).put("label", "Methyl Alarm") to "Alarm ($hr:%02d) set kar diya".format(mn)
        }

        if ("call lagao" in low || "phone lagao" in low || Regex("\\bcall\\s+[a-z0-9+]+").containsMatchIn(low) || "ko call" in low || "pe call" in low) {
            val digits = Regex("[+]?[0-9][0-9\\s-]{6,}").find(rawText)?.value?.replace(Regex("[\\s-]"), "")
            if (!digits.isNullOrBlank()) {
                return JSONObject().put("type", "call_number").put("phone", digits) to "$digits par call laga raha hoon"
            }
            val contactName = rawText
                .replace(Regex("(?i)\\b(please|plz|bhai|methyl|mithayl|ko|pe|par|call|lagao|laga|karo|kr|do|phone|dial)\\b"), " ")
                .replace(Regex("\\s+"), " ")
                .trim()
            if (contactName.isNotEmpty() && contactName.length <= 32) {
                return JSONObject().put("type", "call_contact").put("name", contactName) to "$contactName ko call laga raha hoon"
            }
        }

        if ("whatsapp" in low && ("bhej" in low || "send" in low || "msg" in low || "message" in low)) {
            val msgMatch = Regex("(?:bolo|likho|message|msg|ki|:)\\s+(.+)", RegexOption.IGNORE_CASE).find(rawText)
            val body = msgMatch?.groupValues?.getOrNull(1)?.trim() ?: "Hello!"
            val target = Regex("(.+?)\\s+(?:ko|pe)\\s+whatsapp", RegexOption.IGNORE_CASE).find(rawText)?.groupValues?.getOrNull(1)?.trim().orEmpty()
            return JSONObject().put("type", "send_whatsapp").put("phone", target).put("message", body) to "WhatsApp message open kar diya"
        }
        if ("sms" in low && ("bhej" in low || "send" in low)) {
            val body = Regex("(?:bolo|likho|message|msg|:)\\s+(.+)", RegexOption.IGNORE_CASE).find(rawText)?.groupValues?.getOrNull(1)?.trim() ?: rawText
            val target = Regex("[+]?[0-9]{7,}").find(rawText)?.value ?: ""
            return JSONObject().put("type", "send_sms").put("phone", target).put("message", body) to "SMS open kar diya"
        }

        if (("youtube" in low || "spotify" in low || "gaana" in low || "song" in low) &&
            ("chalao" in low || "play" in low || "lagao" in low || "sunao" in low)
        ) {
            val platform = if ("spotify" in low) "spotify" else "youtube"
            val q = rawText
                .replace(Regex("(?i)\\b(youtube|spotify|pe|par|me|mein|gaana|song|chalao|play|lagao|search|karo|sunao)\\b"), " ")
                .replace(Regex("\\s+"), " ").trim().ifBlank { rawText }
            return JSONObject().put("type", "play_media").put("platform", platform).put("query", q) to "$platform par '$q' khol diya"
        }

        if ("kholo" in low || "khol" in low || "खोलो" in low || "खोल" in low || low.startsWith("open ") || "open kar" in low || "abrir " in low || "ouvrir " in low || "öffnen " in low || "открыть " in low || "開く" in low) {
            val urlMatch = Regex("(https?://[^\\s]+|(?:www\\.)?[a-zA-Z0-9-]+\\.[a-zA-Z]{2,}(?:/[^\\s]*)?)", RegexOption.IGNORE_CASE).find(rawText)
            if (urlMatch != null) {
                return JSONObject().put("type", "search_web").put("url", urlMatch.value).put("query", "") to "${urlMatch.value} khol diya"
            }
            val cleanedTarget = rawText
                .replace(Regex("(?i)\\b(please|plz|app|kholo|khol|खोलो|खोल|open|abrir|ouvrir|öffnen|karo|kr|do|chalu|start|bhai|methyl)\\b"), " ")
                .replace(Regex("\\s+"), " ").trim().lowercase()
            if (cleanedTarget.isNotEmpty() && cleanedTarget.length <= 28) {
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

        if ("google pe search" in low || "google par search" in low) {
            val q = rawText
                .replace(Regex("(?i)\\b(google|pe|par|search|karo|kr)\\b"), " ")
                .replace(Regex("\\s+"), " ").trim().ifBlank { rawText }
            return JSONObject().put("type", "search_web").put("query", q).put("url", "") to "'$q' browser me khol diya"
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
                for (pref in listOf("methyl", "gemma3", "qwen2.5:1.5b", "llama3.2", "qwen2.5")) {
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
                            "You are Methyl, fluent in ALL human languages worldwide. Reply directly in the user's exact language and script. Do NOT mention Akash Raj unless asked who made you. NEVER say 'I cannot'."
                        )
                )
                val start = maxOf(0, memory.length() - 10)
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
        val qWords = Regex("[\\p{L}\\p{M}\\p{N}]{2,}").findAll(low).map { it.value }.toSet()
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
        return bestText
    }

    private fun recallFromCachedTokens(context: Context, low: String): String? {
        val raw = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_TOKEN_BRAIN, null) ?: return null
        return runCatching {
            val root = JSONObject(raw)
            val tokensObj = root.optJSONObject("tokens") ?: return null
            val transitionsObj = root.optJSONObject("transitions") ?: JSONObject()
            val words = Regex("[\\p{L}\\p{M}\\p{N}_']+").findAll(low).map { it.value }.toList()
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
