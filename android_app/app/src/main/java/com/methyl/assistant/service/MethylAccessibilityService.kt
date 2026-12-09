package com.methyl.assistant.service

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.Intent
import android.graphics.Path
import android.graphics.Rect
import android.os.Build
import android.os.Bundle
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
                "system_nav" -> performSystemNav(act.optString("target"))
                "scroll" -> performScroll(act.optString("direction", "down"))
                "tap_text", "tap_node" -> tapByText(act.optString("text"))
                "tap_xy" -> tapCoordinates(act.optDouble("x", 0.5).toFloat(), act.optDouble("y", 0.5).toFloat())
                "type_text" -> typeIntoFocusedOrEditable(act.optString("text"), act.optBoolean("submit", false))
                else -> MethylDeviceExecutor.executeDirect(this, act)
            }
            log.add("$type:${if (ok) "ok" else "skip"}")
        }
        return true to log.joinToString(", ")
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
}
