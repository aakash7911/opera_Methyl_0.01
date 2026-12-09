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
            ttsReady = true
            runCatching { tts?.setLanguage(Locale.getDefault()) }
        }
    }

    private fun detectBestTtsLocale(text: String): Locale {
        for (ch in text) {
            when (ch.code) {
                in 0x0900..0x097F -> return Locale("hi", "IN") // Hindi / Marathi / Nepali
                in 0x0980..0x09FF -> return Locale("bn", "IN") // Bengali / Assamese
                in 0x0A00..0x0A7F -> return Locale("pa", "IN") // Punjabi
                in 0x0A80..0x0AFF -> return Locale("gu", "IN") // Gujarati
                in 0x0B00..0x0B7F -> return Locale("or", "IN") // Odia
                in 0x0B80..0x0BFF -> return Locale("ta", "IN") // Tamil
                in 0x0C00..0x0C7F -> return Locale("te", "IN") // Telugu
                in 0x0C80..0x0CFF -> return Locale("kn", "IN") // Kannada
                in 0x0D00..0x0D7F -> return Locale("ml", "IN") // Malayalam
                in 0x0600..0x06FF -> return Locale("ar")       // Arabic / Urdu / Persian script
                in 0x0400..0x04FF -> return Locale("ru", "RU") // Russian / Cyrillic
                in 0x0E00..0x0E7F -> return Locale("th", "TH") // Thai
                in 0x3040..0x30FF -> return Locale.JAPANESE    // Japanese
                in 0xAC00..0xD7AF -> return Locale.KOREAN      // Korean
                in 0x4E00..0x9FFF -> return Locale.SIMPLIFIED_CHINESE // Chinese
            }
        }
        val low = " ${text.lowercase()} "
        return when {
            listOf(" que ", " para ", " hola", " gracias", " cómo ", " estás ").any { it in low } -> Locale("es", "ES")
            listOf(" bonjour", " merci", " pour ", " avec ", " je suis", " comment ").any { it in low } -> Locale("fr", "FR")
            listOf(" danke", " hallo", " ich ", " und ", " nicht ", " wie ").any { it in low } -> Locale("de", "DE")
            listOf(" obrigado", " olá", " você ", " não ", " como ").any { it in low } -> Locale("pt", "BR")
            listOf(" ciao", " grazie", " come ", " sono ").any { it in low } -> Locale("it", "IT")
            listOf(" terima kasih", " apa kabar", " saya ", " tidak ").any { it in low } -> Locale("id", "ID")
            listOf(" merhaba", " teşekkür", " nasıl ").any { it in low } -> Locale("tr", "TR")
            else -> Locale.getDefault()
        }
    }

    fun speak(text: String) {
        val clean = text.trim()
        if (clean.isEmpty() || !ttsReady) return
        val locale = detectBestTtsLocale(clean)
        val res = runCatching { tts?.setLanguage(locale) }.getOrNull()
        if (res == TextToSpeech.LANG_MISSING_DATA || res == TextToSpeech.LANG_NOT_SUPPORTED) {
            runCatching { tts?.setLanguage(Locale.getDefault()) }
        }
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
                override fun onReadyForSpeech(params: Bundle?) = onState("Listening...")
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

        val langTag = Locale.getDefault().toLanguageTag()
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, langTag)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, langTag)
            putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak in any language...")
        }
        recognizer?.startListening(intent)
    }

    fun destroy() {
        runCatching { recognizer?.destroy() }
        runCatching { tts?.stop(); tts?.shutdown() }
    }
}
