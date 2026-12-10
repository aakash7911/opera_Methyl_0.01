package com.methyl.assistant

import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.methyl.assistant.offline.MethylOfflineBrain
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class MethylBrainLiveTest {

    private fun checkCleanReply(tag: String, prompt: String, reply: String, expectIdentity: Boolean = false) {
        Log.i("METHYL_LIVE_TEST", "[$tag] PROMPT=$prompt")
        Log.i("METHYL_LIVE_TEST", "[$tag] REPLY=$reply")
        assertTrue("Reply blank for $tag", reply.isNotBlank())
        assertFalse("Mojibake found in $tag: $reply", reply.contains("Ġ") || reply.contains("à¤") || reply.contains("\uFFFD"))
        assertFalse("Translator note found in $tag: $reply", reply.contains("This means", ignoreCase = true))
        assertFalse("Token loop found in $tag: $reply", Regex("(\\b\\p{L}+)(?:[-\\s]+\\1){4,}", RegexOption.IGNORE_CASE).containsMatchIn(reply))
        assertFalse("Literal escaped newline in $tag: $reply", reply.contains("\\n"))
        assertFalse("Refusal found in $tag: $reply", reply.lowercase().contains("i cannot") || reply.lowercase().contains("as an ai"))
        if (!expectIdentity) {
            assertFalse("Unsolicited Akash Raj spam in $tag: $reply", reply.lowercase().contains("akash raj"))
        } else {
            assertTrue("Missing founder Akash Raj in identity reply: $reply", reply.lowercase().contains("akash raj"))
        }
    }

    @Test
    fun testAllLanguagesAndActionsOnDevice() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val warmed = MethylOfflineBrain.warmUpBundledModel(ctx)
        Log.i("METHYL_LIVE_TEST", "warmUpBundledModel=$warmed")
        assertTrue("Bundled methyl_brain.litertlm failed to initialize!", warmed)

        val cases = listOf(
            "HINGLISH_CAP" to "mera mtlb kiya krr skte ho tum",
            "HINGLISH_CHAT" to "orr btao",
            "HINGLISH_SLANG" to "ise normal trrike se bat krna nhi ata kiya svdo ko smj nhi pata",
            "HINGLISH_HELP" to "agar phone hang ho jaye to kya karna chahiye?",
            "HINGLISH_HOW" to "chai kaise banate hain?",
            "HINDI" to "भारत की राजधानी क्या है? एक लाइन में बताओ",
            "TAMIL" to "தமிழ்நாட்டின் தலைநகரம் எது?",
            "JAPANESE" to "日本の首都はどこですか？",
        )
        for ((lang, prompt) in cases) {
            val reply = MethylOfflineBrain.handleOfflinePrompt(ctx, prompt, "")
            checkCleanReply(lang, prompt, reply, expectIdentity = false)
        }

        val idReply = MethylOfflineBrain.handleOfflinePrompt(ctx, "tumko kisne banaya", "")
        checkCleanReply("IDENTITY", "tumko kisne banaya", idReply, expectIdentity = true)
    }

    @Test
    fun testQuickHinglishSanity() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        assertTrue("Bundled methyl_brain.litertlm failed to initialize!", MethylOfflineBrain.warmUpBundledModel(ctx))
        val helpReply = MethylOfflineBrain.handleOfflinePrompt(ctx, "agar phone hang ho jaye to kya karna chahiye?", "")
        checkCleanReply("HINGLISH_HELP", "agar phone hang ho jaye to kya karna chahiye?", helpReply)
        val howReply = MethylOfflineBrain.handleOfflinePrompt(ctx, "chai kaise banate hain?", "")
        checkCleanReply("HINGLISH_HOW", "chai kaise banate hain?", howReply)
    }
}
