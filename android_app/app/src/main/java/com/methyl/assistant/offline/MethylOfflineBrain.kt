package com.methyl.assistant.offline

import android.content.Context
import com.methyl.assistant.service.MethylAccessibilityService
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * On-device offline brain for zero-internet execution:
 * 1) Direct phone actions (open apps, torch, volume, calls, nav, timer)
 * 2) Local/LAN/Termux Ollama server if reachable
 * 3) Cached GitHub TokenBrain word-level recall
 */
object MethylOfflineBrain {
    private const val PREFS_NAME = "methyl_offline_store"
    private const val KEY_TOKEN_BRAIN = "offline_token_brain_json"
    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(1200, TimeUnit.MILLISECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    fun saveTokenBrain(context: Context, tbObj: JSONObject) {
        if (tbObj.length() == 0) return
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_TOKEN_BRAIN, tbObj.toString())
            .apply()
    }

    fun handleOfflinePrompt(context: Context, rawText: String, ollamaUrl: String): String {
        val text = rawText.trim()
        val low = text.lowercase()

        // 1. Direct local phone control offline
        val acc = MethylAccessibilityService.current()
        val localAct = parseQuickOfflineAction(low)
        if (localAct != null) {
            if (acc == null) {
                return "Offline Phone Action pehchana ($low), lekin pehle upar 'Permissions' se Phone Control ON karein."
            }
            val (ok, detail) = acc.executeActions(listOf(localAct.first))
            return if (ok) "${localAct.second} ($detail)" else "Offline action run nahi ho paya."
        }

        // 2. Local / Termux / LAN Ollama if reachable
        val olBase = ollamaUrl.trim().trimEnd('/')
        if (olBase.isNotEmpty()) {
            val olReply = tryOllamaOffline(olBase, text)
            if (!olReply.isNullOrBlank()) return olReply
        }

        // 3. Cached TokenBrain word-level recall
        val tbReply = recallFromCachedTokens(context, low)
        if (!tbReply.isNullOrBlank()) return tbReply

        // 4. Built-in Methyl basic conversational replies
        return when {
            listOf("kon ho", "kaun ho", "who made", "kisne banaya", "founder").any { it in low } ->
                "Main Methyl hoon, mujhe Akash Raj ne banaya hai!"
            listOf("kese ho", "kaise ho", "how are you", "kya haal").any { it in low } ->
                "Main bilkul mast hoon bhai! Net abhi band hai, lekin offline Phone Control aur learned memory chal rahi hai."
            listOf("hi", "hello", "hey", "namaste").any { it == low || low.startsWith("$it ") } ->
                "Hello bhai! Offline mode ON hai — aap phone control ('Torch on', 'WhatsApp kholo', 'Back jao') ya basic baat kar sakte hain."
            else ->
                "Abhi phone offline hai. Aap phone commands ('WhatsApp kholo', 'Torch on karo', 'Call lagao') chala sakte hain, ya Server settings mein apna Ollama URL connect kar sakte hain."
        }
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

    private fun tryOllamaOffline(baseUrl: String, prompt: String): String? {
        return runCatching {
            val payload = JSONObject().apply {
                put("model", "methyl")
                put("prompt", prompt)
                put("stream", false)
            }
            val req = Request.Builder()
                .url("$baseUrl/api/generate")
                .post(payload.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
                .build()
            httpClient.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val obj = JSONObject(resp.body?.string().orEmpty())
                obj.optString("response").replace("**", "").trim().takeIf { it.isNotBlank() }
            }
        }.getOrNull()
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
