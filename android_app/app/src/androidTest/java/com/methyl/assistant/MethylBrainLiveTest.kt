package com.methyl.assistant

import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.methyl.assistant.offline.MethylOfflineBrain
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class MethylBrainLiveTest {

    @Test
    fun testLocalPhoneControlAndOnlineRouting() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext

        val idReply = MethylOfflineBrain.tryExecuteLocalPhoneControl(ctx, "tumko kisne banaya")
        assertTrue("Identity missing Akash Raj: $idReply", idReply?.lowercase()?.contains("akash raj") == true)

        val alarmReply = MethylOfflineBrain.tryExecuteLocalPhoneControl(ctx, "Set alarm 9pm")
        assertTrue("Alarm should execute locally: $alarmReply", !alarmReply.isNullOrBlank())

        // General chat/questions MUST return null from tryExecuteLocalPhoneControl so they route straight to Online Methyl AI
        assertNull("General question should go to online server", MethylOfflineBrain.tryExecuteLocalPhoneControl(ctx, "chai kaise banate hain?"))
        assertNull("Help question should go to online server", MethylOfflineBrain.tryExecuteLocalPhoneControl(ctx, "agar phone hang ho jaye to kya karna chahiye?"))
    }
}
