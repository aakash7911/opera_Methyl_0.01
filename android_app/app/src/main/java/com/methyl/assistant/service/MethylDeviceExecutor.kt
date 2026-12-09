package com.methyl.assistant.service

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.provider.AlarmClock
import android.provider.ContactsContract
import android.provider.MediaStore
import android.provider.Settings
import org.json.JSONObject

/**
 * Direct Android OS device & app executor usable from both AccessibilityService and
 * MethylOfflineBrain so standard phone tasks work immediately even without Accessibility gestures.
 */
object MethylDeviceExecutor {

    fun isGestureOnlyAction(type: String): Boolean =
        type in setOf("system_nav", "scroll", "tap_text", "tap_node", "tap_xy", "type_text")

    fun executeDirect(context: Context, act: JSONObject): Boolean {
        return when (act.optString("type", "")) {
            "open_app" -> openApp(context, act.optString("app_name"), act.optString("package"))
            "device_setting" -> handleDeviceSetting(context, act.optString("setting"), act.optString("value"))
            "call_number" -> callPhone(context, act.optString("phone"))
            "call_contact" -> callByContactName(context, act.optString("name"))
            "send_whatsapp" -> openWhatsAppMessage(context, act.optString("phone"), act.optString("message"))
            "send_sms" -> openSmsMessage(context, act.optString("phone"), act.optString("message"))
            "play_media" -> playMedia(context, act.optString("platform", "youtube"), act.optString("query"))
            "search_web" -> openWebSearch(context, act.optString("query"), act.optString("url"))
            "set_timer" -> setTimer(context, act.optInt("seconds", 60), act.optString("label", "Methyl Timer"))
            "set_alarm" -> setAlarm(context, act.optInt("hour", 7), act.optInt("minute", 0), act.optString("label", "Methyl Alarm"))
            "open_camera" -> openCamera(context)
            else -> false
        }
    }

    fun listInstalledAppNames(context: Context): List<Pair<String, String>> {
        val pm = context.packageManager
        val mainIntent = Intent(Intent.ACTION_MAIN, null).addCategory(Intent.CATEGORY_LAUNCHER)
        val resolved = if (Build.VERSION.SDK_INT >= 33) {
            pm.queryIntentActivities(mainIntent, PackageManager.ResolveInfoFlags.of(0))
        } else {
            @Suppress("DEPRECATION")
            pm.queryIntentActivities(mainIntent, 0)
        }
        return resolved.mapNotNull { ri ->
            val label = ri.loadLabel(pm).toString().trim()
            val pkg = ri.activityInfo?.packageName?.trim().orEmpty()
            if (label.isNotEmpty() && pkg.isNotEmpty()) label to pkg else null
        }
    }

    fun openApp(context: Context, appName: String, pkgHint: String = ""): Boolean {
        val pm = context.packageManager
        val pkgCandidates = ArrayList<String>()
        if (pkgHint.isNotBlank()) pkgCandidates.add(pkgHint)
        val needle = appName.trim().lowercase()
        if (needle.isNotBlank()) {
            val apps = listInstalledAppNames(context)
            // Exact match first, then prefix, then substring
            apps.filter { it.first.lowercase() == needle }.forEach { pkgCandidates.add(it.second) }
            apps.filter { it.first.lowercase().startsWith(needle) }.forEach { pkgCandidates.add(it.second) }
            apps.filter { it.first.lowercase().contains(needle) || needle.contains(it.first.lowercase()) }
                .forEach { pkgCandidates.add(it.second) }
        }
        for (pkg in pkgCandidates.distinct()) {
            val launch = pm.getLaunchIntentForPackage(pkg) ?: continue
            launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            val started = runCatching { context.startActivity(launch); true }.getOrDefault(false)
            if (started) return true
        }
        return false
    }

    fun handleDeviceSetting(context: Context, setting: String, value: String): Boolean {
        return when (setting.lowercase()) {
            "flashlight" -> runCatching {
                val cm = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
                val camId = cm.cameraIdList.firstOrNull() ?: return false
                cm.setTorchMode(camId, value.lowercase() != "off")
                true
            }.getOrDefault(false)
            "volume" -> runCatching {
                val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
                when (value.lowercase()) {
                    "up" -> am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI)
                    "down" -> am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI)
                    "mute" -> am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI)
                    "unmute" -> am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_UNMUTE, AudioManager.FLAG_SHOW_UI)
                }
                true
            }.getOrDefault(false)
            "wifi" -> runCatching {
                val panel = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) Settings.Panel.ACTION_WIFI else Settings.ACTION_WIFI_SETTINGS
                context.startActivity(Intent(panel).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }.getOrDefault(false)
            "bluetooth" -> runCatching {
                context.startActivity(Intent(Settings.ACTION_BLUETOOTH_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }.getOrDefault(false)
            "airplane", "network" -> runCatching {
                context.startActivity(Intent(Settings.ACTION_AIRPLANE_MODE_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }.getOrDefault(false)
            "display", "brightness" -> runCatching {
                context.startActivity(Intent(Settings.ACTION_DISPLAY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }.getOrDefault(false)
            "settings" -> runCatching {
                context.startActivity(Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }.getOrDefault(false)
            else -> false
        }
    }

    fun resolveContactPhone(context: Context, name: String): String? {
        if (name.isBlank()) return null
        if (context.checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
            return null
        }
        return runCatching {
            val cursor = context.contentResolver.query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                arrayOf(ContactsContract.CommonDataKinds.Phone.NUMBER),
                "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} LIKE ?",
                arrayOf("%${name.trim()}%"),
                null
            )
            cursor?.use {
                if (it.moveToFirst()) it.getString(0)?.trim()?.takeIf { n -> n.isNotEmpty() } else null
            }
        }.getOrNull()
    }

    fun callPhone(context: Context, phone: String): Boolean {
        val clean = phone.trim()
        if (clean.isEmpty()) return false
        val action = if (context.checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED) {
            Intent.ACTION_CALL
        } else {
            Intent.ACTION_DIAL
        }
        return runCatching {
            context.startActivity(Intent(action, Uri.parse("tel:$clean")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        }.getOrDefault(false)
    }

    fun callByContactName(context: Context, name: String): Boolean {
        val num = resolveContactPhone(context, name)
        if (!num.isNullOrBlank()) return callPhone(context, num)
        return runCatching {
            context.startActivity(Intent(Intent.ACTION_DIAL).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        }.getOrDefault(false)
    }

    fun openWhatsAppMessage(context: Context, phoneOrName: String, message: String): Boolean {
        val digits = phoneOrName.replace(Regex("[^0-9+]"), "")
        val resolvedPhone = if (digits.length >= 7) digits else (resolveContactPhone(context, phoneOrName)?.replace(Regex("[^0-9+]"), "") ?: "")
        val encoded = Uri.encode(message)
        val uri = if (resolvedPhone.isNotBlank()) {
            Uri.parse("https://wa.me/${resolvedPhone.replace("+", "")}?text=$encoded")
        } else {
            Uri.parse("whatsapp://send?text=$encoded")
        }
        val intent = Intent(Intent.ACTION_VIEW, uri).apply { addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) }
        return runCatching { context.startActivity(intent); true }.getOrDefault(false)
    }

    fun openSmsMessage(context: Context, phoneOrName: String, message: String): Boolean {
        val digits = phoneOrName.replace(Regex("[^0-9+]"), "")
        val resolvedPhone = if (digits.length >= 7) digits else (resolveContactPhone(context, phoneOrName) ?: "")
        val uri = Uri.parse("smsto:${Uri.encode(resolvedPhone)}")
        val intent = Intent(Intent.ACTION_SENDTO, uri).apply {
            putExtra("sms_body", message)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        return runCatching { context.startActivity(intent); true }.getOrDefault(false)
    }

    fun playMedia(context: Context, platform: String, query: String): Boolean {
        val q = Uri.encode(query)
        val uri = if (platform.lowercase() == "spotify") {
            Uri.parse("spotify:search:$q")
        } else {
            Uri.parse("https://www.youtube.com/results?search_query=$q")
        }
        return runCatching {
            context.startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        }.getOrDefault(false)
    }

    fun openWebSearch(context: Context, query: String, url: String): Boolean {
        val target = if (url.isNotBlank()) {
            if (url.startsWith("http://") || url.startsWith("https://")) url else "https://$url"
        } else {
            "https://www.google.com/search?q=${Uri.encode(query)}"
        }
        return runCatching {
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(target)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        }.getOrDefault(false)
    }

    fun setTimer(context: Context, seconds: Int, label: String): Boolean {
        val intent = Intent(AlarmClock.ACTION_SET_TIMER).apply {
            putExtra(AlarmClock.EXTRA_LENGTH, seconds.coerceAtLeast(1))
            putExtra(AlarmClock.EXTRA_MESSAGE, label)
            putExtra(AlarmClock.EXTRA_SKIP_UI, false)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        return runCatching { context.startActivity(intent); true }.getOrDefault(false)
    }

    fun setAlarm(context: Context, hour: Int, minute: Int, label: String): Boolean {
        val intent = Intent(AlarmClock.ACTION_SET_ALARM).apply {
            putExtra(AlarmClock.EXTRA_HOUR, hour.coerceIn(0, 23))
            putExtra(AlarmClock.EXTRA_MINUTES, minute.coerceIn(0, 59))
            putExtra(AlarmClock.EXTRA_MESSAGE, label)
            putExtra(AlarmClock.EXTRA_SKIP_UI, false)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        return runCatching { context.startActivity(intent); true }.getOrDefault(false)
    }

    fun openCamera(context: Context): Boolean {
        return runCatching {
            context.startActivity(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        }.getOrDefault(false)
    }
}
