package com.methyl.assistant.voice

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import java.util.Locale

class MethylVoiceController(
    private val context: Context,
    private val onResult: (String) -> Unit,
    private val onState: (String) -> Unit
) : TextToSpeech.OnInitListener {

    private var recognizer: SpeechRecognizer? = null
    private var tts: TextToSpeech? = TextToSpeech(context.applicationContext, this)
    private var ttsReady = false

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) {
            val res = tts?.setLanguage(Locale("en", "IN"))
            ttsReady = res != TextToSpeech.LANG_MISSING_DATA && res != TextToSpeech.LANG_NOT_SUPPORTED
        }
    }

    fun speak(text: String) {
        val clean = text.trim()
        if (clean.isEmpty() || !ttsReady) return
        val hasDevanagari = clean.any { it in '\u0900'..'\u097F' }
        tts?.setLanguage(if (hasDevanagari) Locale("hi", "IN") else Locale("en", "IN"))
        tts?.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "methyl_reply")
    }

    fun stopSpeaking() {
        runCatching { tts?.stop() }
    }

    fun startListening() {
        if (!SpeechRecognizer.isRecognitionAvailable(context)) {
            onState("Speech recognition unavailable on this device")
            return
        }
        recognizer?.destroy()
        recognizer = SpeechRecognizer.createSpeechRecognizer(context).apply {
            setRecognitionListener(object : RecognitionListener {
                override fun onReadyForSpeech(params: Bundle?) = onState("Listening... Bolo ✨")
                override fun onBeginningOfSpeech() = onState("Sun raha hoon...")
                override fun onRmsChanged(rmsdB: Float) {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEndOfSpeech() = onState("Samajh raha hoon...")

                override fun onError(error: Int) {
                    onState("Voice error ($error) — dubara tap karein")
                }

                override fun onResults(results: Bundle?) {
                    val matches = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    val best = matches?.firstOrNull().orEmpty().trim()
                    if (best.isNotEmpty()) {
                        onResult(best)
                    } else {
                        onState("Kuch sunai nahi diya — dubara bolein")
                    }
                }

                override fun onPartialResults(partialResults: Bundle?) {}
                override fun onEvent(eventType: Int, params: Bundle?) {}
            })
        }

        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-IN")
            putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            putExtra(RecognizerIntent.EXTRA_PROMPT, "Methyl ko batayein kya karna hai...")
        }
        recognizer?.startListening(intent)
    }

    fun destroy() {
        runCatching { recognizer?.destroy() }
        runCatching { tts?.stop(); tts?.shutdown() }
    }
}
