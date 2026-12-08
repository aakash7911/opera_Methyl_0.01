package com.methyl.assistant.scheduler

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Restores exact AlarmManager schedules offline after device reboot. */
class MethylBootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            MethylScheduleStore.rearmAllPendingAlarms(context)
        }
    }
}
