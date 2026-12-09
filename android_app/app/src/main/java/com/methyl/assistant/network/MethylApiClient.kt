package com.methyl.assistant.network

import android.os.Build
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.URLEncoder
import java.util.TimeZone
import java.util.concurrent.TimeUnit

data class PhoneCommandResponse(
    val ok: Boolean,
    val speak: String,
    val requiresConfirm: Boolean,
    val actions: List<JSONObject>,
    val source: String,
    val scheduledTask: JSONObject? = null,
    val callRule: JSONObject? = null
)

data class PendingBatch(
    val batchId: String,
    val command: String,
    val speak: String,
    val requiresConfirm: Boolean,
    val actions: List<JSONObject>
)

class MethylApiClient(private var baseUrl: String) {
    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(45, TimeUnit.SECONDS)
        .build()

    private val jsonMedia = "application/json; charset=utf-8".toMediaType()

    fun setBaseUrl(url: String) {
        baseUrl = url.trim().trimEnd('/')
    }

    fun getBaseUrl(): String = baseUrl

    suspend fun sendPhoneCommand(
        token: String,
        userId: String,
        command: String,
        screenContext: JSONObject
    ): PhoneCommandResponse = withContext(Dispatchers.IO) {
        val bodyObj = JSONObject().apply {
            put("token", token)
            put("user_id", userId)
            put("command", command)
            put("screen_context", screenContext)
            put("auto_queue", false)
            put("use_ai", true)
            put("tz_offset_minutes", TimeZone.getDefault().rawOffset / 60000)
        }
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/phone/command")
            .post(bodyObj.toString().toRequestBody(jsonMedia))
            .build()

        client.newCall(req).execute().use { resp ->
            val raw = resp.body?.string().orEmpty()
            val obj = if (raw.isNotEmpty()) JSONObject(raw) else JSONObject()
            val arr = obj.optJSONArray("actions") ?: JSONArray()
            val actions = buildList {
                for (i in 0 until arr.length()) {
                    arr.optJSONObject(i)?.let { add(it) }
                }
            }
            PhoneCommandResponse(
                ok = resp.isSuccessful && obj.optBoolean("ok", true),
                speak = obj.optString("speak", if (resp.isSuccessful) "Done." else "Command error."),
                requiresConfirm = obj.optBoolean("requires_confirm", false),
                actions = actions,
                source = obj.optString("source", "local"),
                scheduledTask = obj.optJSONObject("scheduled_task"),
                callRule = obj.optJSONObject("call_rule")
            )
        }
    }

    suspend fun pollPendingBatches(
        token: String,
        userId: String,
        activeApp: String
    ): List<PendingBatch> = withContext(Dispatchers.IO) {
        val qToken = URLEncoder.encode(token, "UTF-8")
        val qUser = URLEncoder.encode(userId, "UTF-8")
        val qDev = URLEncoder.encode("${Build.MANUFACTURER} ${Build.MODEL}", "UTF-8")
        val qApp = URLEncoder.encode(activeApp, "UTF-8")
        val url = "${baseUrl.trimEnd('/')}/api/phone/poll?token=$qToken&user_id=$qUser&device_name=$qDev&active_app=$qApp"
        val req = Request.Builder().url(url).get().build()

        client.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) return@withContext emptyList()
            val raw = resp.body?.string().orEmpty()
            if (raw.isEmpty()) return@withContext emptyList()
            val obj = JSONObject(raw)
            val items = obj.optJSONArray("batches") ?: return@withContext emptyList()
            buildList {
                for (i in 0 until items.length()) {
                    val b = items.optJSONObject(i) ?: continue
                    val arr = b.optJSONArray("actions") ?: JSONArray()
                    val acts = buildList {
                        for (j in 0 until arr.length()) {
                            arr.optJSONObject(j)?.let { add(it) }
                        }
                    }
                    add(
                        PendingBatch(
                            batchId = b.optString("batch_id", ""),
                            command = b.optString("command", ""),
                            speak = b.optString("speak", ""),
                            requiresConfirm = b.optBoolean("requires_confirm", false),
                            actions = acts
                        )
                    )
                }
            }
        }
    }

    suspend fun ackExecution(
        token: String,
        userId: String,
        batchId: String,
        ok: Boolean,
        detail: String,
        activeApp: String
    ) = withContext(Dispatchers.IO) {
        val bodyObj = JSONObject().apply {
            put("token", token)
            put("user_id", userId)
            put("batch_id", batchId)
            put("ok", ok)
            put("detail", detail)
            put("active_app", activeApp)
        }
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/phone/ack")
            .post(bodyObj.toString().toRequestBody(jsonMedia))
            .build()
        runCatching { client.newCall(req).execute().close() }
    }

    suspend fun fetchSchedules(token: String, userId: String): JSONObject? = withContext(Dispatchers.IO) {
        val url = "${baseUrl.trimEnd('/')}/api/phone/schedules?token=${URLEncoder.encode(token, "UTF-8")}&user_id=${URLEncoder.encode(userId, "UTF-8")}"
        val req = Request.Builder().url(url).get().build()
        runCatching {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val raw = resp.body?.string().orEmpty()
                if (raw.isNotBlank()) JSONObject(raw) else null
            }
        }.getOrNull()
    }

    suspend fun fetchOfflinePack(token: String, userId: String): JSONObject? = withContext(Dispatchers.IO) {
        val url = "${baseUrl.trimEnd('/')}/api/phone/offline-pack?token=${URLEncoder.encode(token, "UTF-8")}&user_id=${URLEncoder.encode(userId, "UTF-8")}"
        val req = Request.Builder().url(url).get().build()
        runCatching {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val raw = resp.body?.string().orEmpty()
                if (raw.isNotBlank()) JSONObject(raw) else null
            }
        }.getOrNull()
    }

    suspend fun ackSchedule(token: String, userId: String, ackObj: JSONObject) = withContext(Dispatchers.IO) {
        val bodyObj = JSONObject(ackObj.toString()).apply {
            put("token", token)
            put("user_id", userId)
        }
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/phone/schedules/ack")
            .post(bodyObj.toString().toRequestBody(jsonMedia))
            .build()
        runCatching { client.newCall(req).execute().close() }
    }

    suspend fun pushSyncData(token: String, userId: String, payloadObj: JSONObject): JSONObject? = withContext(Dispatchers.IO) {
        val bodyObj = JSONObject().apply {
            put("token", token)
            put("user_id", userId)
            put("chat_id", "offline_sync")
            put("turns", payloadObj.optJSONArray("turns") ?: JSONArray())
            put("schedules", payloadObj.optJSONArray("schedules") ?: JSONArray())
        }
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/phone/sync-data")
            .post(bodyObj.toString().toRequestBody(jsonMedia))
            .build()
        runCatching {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val raw = resp.body?.string().orEmpty()
                if (raw.isNotBlank()) JSONObject(raw) else null
            }
        }.getOrNull()
    }

    suspend fun checkAppUpdate(): JSONObject? = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/api/app/version")
            .get()
            .build()
        runCatching {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val raw = resp.body?.string().orEmpty()
                if (raw.isNotBlank()) JSONObject(raw) else null
            }
        }.getOrNull()
    }

    suspend fun downloadApkToFile(downloadUrl: String, destFile: File): Boolean = withContext(Dispatchers.IO) {
        val target = if (downloadUrl.startsWith("http://") || downloadUrl.startsWith("https://")) {
            downloadUrl
        } else {
            "${baseUrl.trimEnd('/')}/${downloadUrl.trimStart('/')}"
        }
        val dlClient = client.newBuilder().readTimeout(180, TimeUnit.SECONDS).build()
        val req = Request.Builder().url(target).get().build()
        runCatching {
            dlClient.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching false
                val stream = resp.body?.byteStream() ?: return@runCatching false
                destFile.parentFile?.mkdirs()
                FileOutputStream(destFile).use { out ->
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val read = stream.read(buf)
                        if (read <= 0) break
                        out.write(buf, 0, read)
                    }
                    out.flush()
                }
                destFile.exists() && destFile.length() > 100_000L
            }
        }.getOrDefault(false)
    }
}
