package com.methyl.assistant.service

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Path
import android.graphics.Rect
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.AlarmClock
import android.provider.ContactsContract
import android.provider.Settings
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONArray
import org.json.JSONObject
import java.lang.ref.WeakReference

class MethylAccessibilityService : AccessibilityService() {

    companion object {
        @Volatile
        private var instanceRef: WeakReference<MethylAccessibilityService>? = null

        fun current(): MethylAccessibilityService? = instanceRef?.get()
        fun isEnabled(): Boolean = current() != null
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instanceRef = WeakReference(this)
    }

    override fun onUnbind(intent: Intent?): Boolean {
        instanceRef = null
        return super.onUnbind(intent)
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Passive observation: rootInActiveWindow is read on demand during command execution.
    }

    override fun onInterrupt() {}

    fun extractScreenContext(): JSONObject {
        val root = rootInActiveWindow ?: return JSONObject()
        val pkg = root.packageName?.toString().orEmpty()
        val clickable = JSONArray()
        val visible = JSONArray()
        val seen = HashSet<String>()

        fun walk(node: AccessibilityNodeInfo?, depth: Int) {
            if (node == null || depth > 14 || clickable.length() >= 25) return
            val label = (node.text ?: node.contentDescription ?: "").toString().trim()
            if (label.isNotEmpty() && label.length <= 60 && seen.add(label)) {
                if (node.isClickable) clickable.put(label) else if (visible.length() < 15) visible.put(label)
            }
            for (i in 0 until node.childCount) {
                walk(node.getChild(i), depth + 1)
            }
        }
        walk(root, 0)

        return JSONObject().apply {
            put("package", pkg)
            put("clickable_texts", clickable)
            put("visible_texts", visible)
        }
    }

    fun executeActions(actions: List<JSONObject>): Pair<Boolean, String> {
        if (actions.isEmpty()) return true to "No device action"
        val log = ArrayList<String>()
        for (act in actions) {
            val type = act.optString("type", "")
            val ok = when (type) {
                "open_app" -> openApp(act.optString("app_name"), act.optString("package"))
                "system_nav" -> performSystemNav(act.optString("target"))
                "scroll" -> performScroll(act.optString("direction", "down"))
                "tap_text", "tap_node" -> tapByText(act.optString("text"))
                "tap_xy" -> tapCoordinates(act.optDouble("x", 0.5).toFloat(), act.optDouble("y", 0.5).toFloat())
                "type_text" -> typeIntoFocusedOrEditable(act.optString("text"), act.optBoolean("submit", false))
                "device_setting" -> handleDeviceSetting(act.optString("setting"), act.optString("value"))
                "call_number" -> callPhone(act.optString("phone"))
                "call_contact" -> callByContactName(act.optString("name"))
                "send_whatsapp" -> openWhatsAppMessage(act.optString("phone"), act.optString("message"))
                "play_media" -> playMedia(act.optString("platform", "youtube"), act.optString("query"))
                "search_web" -> openWebSearch(act.optString("query"), act.optString("url"))
                "set_timer" -> setTimer(act.optInt("seconds", 60), act.optString("label", "Methyl Timer"))
                else -> true
            }
            log.add("$type:${if (ok) "ok" else "skip"}")
        }
        return true to log.joinToString(", ")
    }

    private fun openApp(appName: String, pkgHint: String): Boolean {
        val pm = packageManager
        val pkgCandidates = ArrayList<String>()
        if (pkgHint.isNotBlank()) pkgCandidates.add(pkgHint)
        if (appName.isNotBlank()) {
            val mainIntent = Intent(Intent.ACTION_MAIN, null).addCategory(Intent.CATEGORY_LAUNCHER)
            val resolved = if (Build.VERSION.SDK_INT >= 33) {
                pm.queryIntentActivities(mainIntent, PackageManager.ResolveInfoFlags.of(0))
            } else {
                @Suppress("DEPRECATION")
                pm.queryIntentActivities(mainIntent, 0)
            }
            val needle = appName.lowercase()
            for (ri in resolved) {
                val label = ri.loadLabel(pm).toString().lowercase()
                if (label == needle || label.contains(needle)) {
                    pkgCandidates.add(ri.activityInfo.packageName)
                }
            }
        }
        for (pkg in pkgCandidates.distinct()) {
            val launch = pm.getLaunchIntentForPackage(pkg) ?: continue
            launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            startActivity(launch)
            return true
        }
        return false
    }

    private fun performSystemNav(target: String): Boolean {
        val code = when (target.lowercase()) {
            "back" -> GLOBAL_ACTION_BACK
            "home" -> GLOBAL_ACTION_HOME
            "recents" -> GLOBAL_ACTION_RECENTS
            "notifications" -> GLOBAL_ACTION_NOTIFICATIONS
            "quick_settings" -> GLOBAL_ACTION_QUICK_SETTINGS
            "screenshot" -> if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) GLOBAL_ACTION_TAKE_SCREENSHOT else return false
            else -> return false
        }
        return performGlobalAction(code)
    }

    private fun performScroll(direction: String): Boolean {
        val dm = resources.displayMetrics
        val cx = dm.widthPixels / 2f
        val topY = dm.heightPixels * 0.25f
        val botY = dm.heightPixels * 0.78f
        val path = Path()
        when (direction.lowercase()) {
            "up" -> { path.moveTo(cx, topY); path.lineTo(cx, botY) }
            else -> { path.moveTo(cx, botY); path.lineTo(cx, topY) }
        }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 280))
            .build()
        return dispatchGesture(gesture, null, null)
    }

    private fun tapByText(targetText: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val needle = targetText.trim().lowercase()
        if (needle.isEmpty()) return false

        fun findMatching(node: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
            if (node == null) return null
            val txt = (node.text ?: node.contentDescription ?: "").toString().lowercase()
            if (txt == needle || txt.contains(needle)) return node
            for (i in 0 until node.childCount) {
                findMatching(node.getChild(i))?.let { return it }
            }
            return null
        }

        val match = findMatching(root) ?: return false
        var clickableNode: AccessibilityNodeInfo? = match
        while (clickableNode != null && !clickableNode.isClickable) {
            clickableNode = clickableNode.parent
        }
        if (clickableNode != null && clickableNode.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {
            return true
        }
        val rect = Rect()
        match.getBoundsInScreen(rect)
        return dispatchTap(rect.centerX().toFloat(), rect.centerY().toFloat())
    }

    private fun tapCoordinates(normX: Float, normY: Float): Boolean {
        val dm = resources.displayMetrics
        val px = if (normX <= 1.0f) normX * dm.widthPixels else normX
        val py = if (normY <= 1.0f) normY * dm.heightPixels else normY
        return dispatchTap(px, py)
    }

    private fun dispatchTap(x: Float, y: Float): Boolean {
        val path = Path().apply { moveTo(x.coerceAtLeast(1f), y.coerceAtLeast(1f)) }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 60))
            .build()
        return dispatchGesture(gesture, null, null)
    }

    private fun typeIntoFocusedOrEditable(text: String, submit: Boolean): Boolean {
        val root = rootInActiveWindow ?: return false
        var target: AccessibilityNodeInfo? = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
        if (target == null || !target.isEditable) {
            target = findEditable(root)
        }
        val inputNode = target ?: return false
        inputNode.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        val args = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) }
        val ok = inputNode.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
        if (ok && submit && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            inputNode.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
        }
        return ok
    }

    private fun findEditable(node: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        if (node == null) return null
        if (node.isEditable && node.isVisibleToUser) return node
        for (i in 0 until node.childCount) {
            findEditable(node.getChild(i))?.let { return it }
        }
        return null
    }

    private fun handleDeviceSetting(setting: String, value: String): Boolean {
        return when (setting.lowercase()) {
            "flashlight" -> runCatching {
                val cm = getSystemService(Context.CAMERA_SERVICE) as CameraManager
                val camId = cm.cameraIdList.firstOrNull() ?: return false
                cm.setTorchMode(camId, value.lowercase() != "off")
                true
            }.getOrDefault(false)
            "volume" -> runCatching {
                val am = getSystemService(Context.AUDIO_SERVICE) as AudioManager
                when (value.lowercase()) {
                    "up" -> am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI)
                    "down" -> am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI)
                    "mute" -> am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI)
                }
                true
            }.getOrDefault(false)
            "wifi" -> {
                val panel = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) Settings.Panel.ACTION_WIFI else Settings.ACTION_WIFI_SETTINGS
                startActivity(Intent(panel).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }
            "bluetooth" -> {
                startActivity(Intent(Settings.ACTION_BLUETOOTH_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }
            else -> false
        }
    }

    private fun callPhone(phone: String): Boolean {
        val clean = phone.trim()
        if (clean.isEmpty()) return false
        val action = if (checkSelfPermission(android.Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED) {
            Intent.ACTION_CALL
        } else {
            Intent.ACTION_DIAL
        }
        startActivity(Intent(action, Uri.parse("tel:$clean")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return true
    }

    private fun callByContactName(name: String): Boolean {
        if (checkSelfPermission(android.Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED) {
            val cursor = contentResolver.query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                arrayOf(ContactsContract.CommonDataKinds.Phone.NUMBER),
                "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} LIKE ?",
                arrayOf("%$name%"),
                null
            )
            cursor?.use {
                if (it.moveToFirst()) {
                    val number = it.getString(0)
                    if (!number.isNullOrBlank()) return callPhone(number)
                }
            }
        }
        startActivity(Intent(Intent.ACTION_DIAL).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return true
    }

    private fun openWhatsAppMessage(phone: String, message: String): Boolean {
        val encoded = Uri.encode(message)
        val uri = if (phone.isNotBlank()) {
            Uri.parse("https://wa.me/${phone.replace("+", "")}?text=$encoded")
        } else {
            Uri.parse("whatsapp://send?text=$encoded")
        }
        val intent = Intent(Intent.ACTION_VIEW, uri).apply { addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) }
        return runCatching { startActivity(intent); true }.getOrDefault(false)
    }

    private fun playMedia(platform: String, query: String): Boolean {
        val q = Uri.encode(query)
        val uri = if (platform.lowercase() == "spotify") {
            Uri.parse("spotify:search:$q")
        } else {
            Uri.parse("https://www.youtube.com/results?search_query=$q")
        }
        startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return true
    }

    private fun openWebSearch(query: String, url: String): Boolean {
        val target = if (url.isNotBlank()) url else "https://www.google.com/search?q=${Uri.encode(query)}"
        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(target)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return true
    }

    private fun setTimer(seconds: Int, label: String): Boolean {
        val intent = Intent(AlarmClock.ACTION_SET_TIMER).apply {
            putExtra(AlarmClock.EXTRA_LENGTH, seconds)
            putExtra(AlarmClock.EXTRA_MESSAGE, label)
            putExtra(AlarmClock.EXTRA_SKIP_UI, false)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        return runCatching { startActivity(intent); true }.getOrDefault(false)
    }
}
