package com.methyl.assistant.scheduler

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.telecom.TelecomManager
import android.telephony.TelephonyManager
import java.util.Locale

/**
 * Watches incoming calls when user enabled Methyl Auto-Answer mode.
 * If user does not pick up within `delaySec`, answers via TelecomManager, enables speakerphone,
 * and delivers the pre-saved Hinglish reply script offline or online.
 */
class MethylCallReceiver : BroadcastReceiver() {

    companion object {
        @Volatile
        private var currentPhoneState: String = TelephonyManager.EXTRA_STATE_IDLE
    }

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != TelephonyManager.ACTION_PHONE_STATE_CHANGED) return
        val state = intent.getStringExtra(TelephonyManager.EXTRA_STATE) ?: return
        currentPhoneState = state

        if (state != TelephonyManager.EXTRA_STATE_RINGING) return
        val rule = MethylScheduleStore.getCallRule(context)
        if (!rule.enabled) return

        val appCtx = context.applicationContext
        Handler(Looper.getMainLooper()).postDelayed({
            if (currentPhoneState != TelephonyManager.EXTRA_STATE_RINGING) return@postDelayed
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P &&
                appCtx.checkSelfPermission(Manifest.permission.ANSWER_PHONE_CALLS) == PackageManager.PERMISSION_GRANTED
            ) {
                val tm = appCtx.getSystemService(Context.TELECOM_SERVICE) as TelecomManager
                @Suppress("DEPRECATION")
                val accepted = runCatching { tm.acceptRingingCall(); true }.getOrDefault(false)
                if (accepted && rule.replyScript.isNotBlank()) {
                    Handler(Looper.getMainLooper()).postDelayed({
                        runCatching {
                            val am = appCtx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
                            @Suppress("DEPRECATION")
                            am.isSpeakerphoneOn = true
                        }
                        var tts: TextToSpeech? = null
                        tts = TextToSpeech(appCtx) { st ->
                            if (st == TextToSpeech.SUCCESS) {
                                tts?.setLanguage(Locale("en", "IN"))
                                tts?.speak(rule.replyScript, TextToSpeech.QUEUE_FLUSH, null, "methyl_call_reply")
                            }
                        }
                    }, 950L)
                }
            }
        }, rule.delaySec * 1000L)
    }
}
