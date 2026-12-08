package com.methyl.assistant.scheduler

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.speech.tts.TextToSpeech
import com.methyl.assistant.service.MethylAccessibilityService
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

/**
 * Fires at exact scheduled timestamp from AlarmManager and executes pre-saved local actions
 * using zero internet if offline, then queues status ack for next online GitHub sync.
 */
class MethylScheduledTaskReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        val taskId = intent.getStringExtra("task_id").orEmpty()
        if (taskId.isBlank()) return

        val task = MethylScheduleStore.getTask(context, taskId) ?: return
        if (task.optString("status") != "pending") return

        val arr = task.optJSONArray("actions") ?: JSONArray()
        val actions = ArrayList<JSONObject>()
        for (i in 0 until arr.length()) {
            arr.optJSONObject(i)?.let { actions.add(it) }
        }

        val acc = MethylAccessibilityService.current()
        val (ok, detail) = if (acc != null) {
            acc.executeActions(actions)
        } else {
            false to "AccessibilityService inactive at trigger time"
        }

        val speakText = task.optString("call_script").ifBlank { task.optString("speak_text") }
        if (speakText.isNotBlank()) {
            speakOffline(context.applicationContext, speakText)
        }

        val isOffline = !isNetworkOnline(context)
        MethylScheduleStore.markExecutedLocally(context, taskId, ok, detail, isOffline)
    }

    private fun isNetworkOnline(context: Context): Boolean {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val net = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(net) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private fun speakOffline(appCtx: Context, text: String) {
        var tts: TextToSpeech? = null
        tts = TextToSpeech(appCtx) { status ->
            if (status == TextToSpeech.SUCCESS) {
                tts?.setLanguage(Locale("en", "IN"))
                tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "methyl_sched_tts")
            }
        }
    }
}
