package com.methyl.assistant.scheduler

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject

data class OfflineCallRule(
    val enabled: Boolean,
    val delaySec: Int,
    val replyScript: String
)

/**
 * Persists pre-defined GitHub schedules locally on device and arms exact OS alarms
 * so scheduled phone actions run on time even when internet is completely OFF.
 */
object MethylScheduleStore {
    private const val PREFS_NAME = "methyl_offline_store"
    private const val KEY_TASKS = "offline_tasks_json"
    private const val KEY_CALL_RULE = "offline_call_rule_json"
    private const val KEY_PENDING_ACKS = "offline_pending_acks_json"

    fun saveCallRule(context: Context, ruleObj: JSONObject) {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_CALL_RULE, ruleObj.toString())
            .apply()
    }

    fun getCallRule(context: Context): OfflineCallRule {
        val raw = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_CALL_RULE, null)
            ?: return OfflineCallRule(false, 5, "Hello, main Akash ka AI assistant Methyl bol raha hoon.")
        return runCatching {
            val obj = JSONObject(raw)
            OfflineCallRule(
                enabled = obj.optBoolean("enabled", false),
                delaySec = obj.optInt("delay_sec", 5).coerceIn(2, 25),
                replyScript = obj.optString("reply_script", "Hello, main Akash ka assistant Methyl bol raha hoon.")
            )
        }.getOrDefault(OfflineCallRule(false, 5, "Hello, main Akash ka assistant Methyl bol raha hoon."))
    }

    fun upsertTaskAndArm(context: Context, task: JSONObject) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val arr = JSONArray(prefs.getString(KEY_TASKS, "[]") ?: "[]")
        val taskId = task.optString("task_id", "")
        if (taskId.isBlank()) return

        val next = JSONArray()
        for (i in 0 until arr.length()) {
            val item = arr.optJSONObject(i) ?: continue
            if (item.optString("task_id") != taskId) next.put(item)
        }
        next.put(task)
        prefs.edit().putString(KEY_TASKS, next.toString()).apply()

        if (task.optString("status", "pending") == "pending") {
            armAlarm(context, taskId, task.optLong("trigger_at_ms", 0L))
        }
    }

    fun syncFromServerDoc(context: Context, doc: JSONObject) {
        doc.optJSONObject("call_rule")?.let { saveCallRule(context, it) }
        val serverTasks = doc.optJSONArray("tasks") ?: return

        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val existingOfflineDone = HashSet<String>()
        val existingArr = JSONArray(prefs.getString(KEY_TASKS, "[]") ?: "[]")
        for (i in 0 until existingArr.length()) {
            val item = existingArr.optJSONObject(i) ?: continue
            if (item.optBoolean("executed_offline", false)) {
                existingOfflineDone.add(item.optString("task_id"))
            }
        }

        val merged = JSONArray()
        for (i in 0 until serverTasks.length()) {
            val t = serverTasks.optJSONObject(i) ?: continue
            val tid = t.optString("task_id")
            if (existingOfflineDone.contains(tid)) continue
            merged.put(t)
            if (t.optString("status") == "pending") {
                armAlarm(context, tid, t.optLong("trigger_at_ms", 0L))
            }
        }
        prefs.edit().putString(KEY_TASKS, merged.toString()).apply()
    }

    fun getTask(context: Context, taskId: String): JSONObject? {
        val raw = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).getString(KEY_TASKS, "[]") ?: "[]"
        val arr = JSONArray(raw)
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            if (obj.optString("task_id") == taskId) return obj
        }
        return null
    }

    fun markExecutedLocally(context: Context, taskId: String, ok: Boolean, detail: String, offline: Boolean) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val arr = JSONArray(prefs.getString(KEY_TASKS, "[]") ?: "[]")
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            if (obj.optString("task_id") == taskId) {
                obj.put("status", if (ok) "executed" else "failed")
                obj.put("executed_offline", offline)
                obj.put("detail", detail)
            }
        }
        val acks = JSONArray(prefs.getString(KEY_PENDING_ACKS, "[]") ?: "[]")
        acks.put(
            JSONObject().apply {
                put("task_id", taskId)
                put("ok", ok)
                put("detail", detail)
                put("executed_offline", offline)
            }
        )
        prefs.edit()
            .putString(KEY_TASKS, arr.toString())
            .putString(KEY_PENDING_ACKS, acks.toString())
            .apply()
    }

    fun popPendingAcks(context: Context): List<JSONObject> {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val arr = JSONArray(prefs.getString(KEY_PENDING_ACKS, "[]") ?: "[]")
        val list = ArrayList<JSONObject>()
        for (i in 0 until arr.length()) {
            arr.optJSONObject(i)?.let { list.add(it) }
        }
        if (list.isNotEmpty()) {
            prefs.edit().putString(KEY_PENDING_ACKS, "[]").apply()
        }
        return list
    }

    fun rearmAllPendingAlarms(context: Context) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val arr = JSONArray(prefs.getString(KEY_TASKS, "[]") ?: "[]")
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            if (obj.optString("status") == "pending") {
                armAlarm(context, obj.optString("task_id"), obj.optLong("trigger_at_ms", 0L))
            }
        }
    }

    fun armAlarm(context: Context, taskId: String, triggerAtMs: Long) {
        if (taskId.isBlank() || triggerAtMs <= 0L) return
        val am = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(context, MethylScheduledTaskReceiver::class.java).apply {
            action = "com.methyl.assistant.ACTION_RUN_SCHEDULED_TASK"
            putExtra("task_id", taskId)
        }
        val pi = PendingIntent.getBroadcast(
            context,
            taskId.hashCode(),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val fireAt = maxOf(triggerAtMs, System.currentTimeMillis() + 500L)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            if (am.canScheduleExactAlarms()) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, fireAt, pi)
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, fireAt, pi)
            }
        } else {
            am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, fireAt, pi)
        }
    }
}
