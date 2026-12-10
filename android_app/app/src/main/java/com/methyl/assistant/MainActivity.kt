package com.methyl.assistant

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlarmManager
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.View
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import com.methyl.assistant.network.MethylApiClient
import com.methyl.assistant.offline.MethylOfflineBrain
import com.methyl.assistant.scheduler.MethylScheduleStore
import com.methyl.assistant.service.MethylAccessibilityService
import com.methyl.assistant.voice.MethylVoiceController
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private lateinit var statusBadge: TextView
    private lateinit var btnPerms: Button
    private lateinit var apiClient: MethylApiClient
    private lateinit var voiceController: MethylVoiceController

    private var fileUploadCallback: ValueCallback<Array<Uri>>? = null
    private var currentJwtToken: String = ""
    private var currentUserId: String = "default"
    private var promptedPermsThisSession: Boolean = false

    private val prefs by lazy { getSharedPreferences("methyl_prefs", MODE_PRIVATE) }

    private val runtimePermsLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { results ->
        updatePermissionSummary()
        val micGranted = results[Manifest.permission.RECORD_AUDIO] == true ||
            hasPermission(Manifest.permission.RECORD_AUDIO)
        if (!micGranted) {
            Toast.makeText(this, "Mic permission deny hui — voice ke liye Allow karein.", Toast.LENGTH_SHORT).show()
        }
        // Re-open wizard if Accessibility or Exact Alarms are still missing
        if (!MethylAccessibilityService.isEnabled()) {
            showPermissionPopupWizard()
        }
    }

    private val fileChooserLauncher = registerForActivityResult(
        ActivityResultContracts.GetContent()
    ) { uri ->
        val cb = fileUploadCallback
        fileUploadCallback = null
        if (uri != null) cb?.onReceiveValue(arrayOf(uri)) else cb?.onReceiveValue(null)
    }

    inner class MethylNativeBridge {
        @JavascriptInterface
        fun startVoice() {
            runOnUiThread {
                syncJwtFromWebView()
                if (hasPermission(Manifest.permission.RECORD_AUDIO)) {
                    voiceController.startListening()
                } else {
                    requestRuntimePermissionPopups()
                }
            }
        }

        @JavascriptInterface
        fun tryHandleLocalPhoneControl(text: String): String {
            voiceController.stopSpeaking()
            return MethylOfflineBrain.tryExecuteLocalPhoneControl(this@MainActivity, text).orEmpty()
        }

        @JavascriptInterface
        fun speakText(text: String) {
            runOnUiThread {
                val clean = text.trim()
                if (clean.isNotEmpty()) voiceController.speak(clean)
            }
        }

        @JavascriptInterface
        fun handleOfflinePrompt(text: String): String {
            voiceController.stopSpeaking()
            val olUrl = prefs.getString("ollama_url", "http://127.0.0.1:11434").orEmpty()
            return MethylOfflineBrain.handleOfflinePrompt(this@MainActivity, text, olUrl)
        }

        @JavascriptInterface
        fun requestOfflineReply(text: String) {
            requestOfflineReplyWithMode(text, false)
        }

        @JavascriptInterface
        fun requestOfflineReplyWithMode(text: String, fromVoice: Boolean) {
            if (!fromVoice) voiceController.stopSpeaking()
            lifecycleScope.launch(Dispatchers.IO) {
                val olUrl = prefs.getString("ollama_url", "http://127.0.0.1:11434").orEmpty()
                val reply = MethylOfflineBrain.handleOfflinePrompt(this@MainActivity, text, olUrl)
                runOnUiThread {
                    if (fromVoice) {
                        voiceController.speak(reply)
                    } else {
                        voiceController.stopSpeaking()
                    }
                    val safeReply = JSONObject.quote(reply)
                    webView.evaluateJavascript(
                        "window.onMethylOfflineReply && window.onMethylOfflineReply($safeReply);",
                        null
                    )
                }
            }
        }

        @JavascriptInterface
        fun openPermissions() {
            runOnUiThread { showPermissionPopupWizard() }
        }

        @JavascriptInterface
        fun openServerSettings() {
            runOnUiThread { showServerSettingsDialog() }
        }

        @JavascriptInterface
        fun syncDataNow() {
            lifecycleScope.launch(Dispatchers.IO) {
                syncLocalAndRemoteData()
            }
        }

        @JavascriptInterface
        fun checkAppUpdate() {
            runOnUiThread { checkForAppUpdate(silent = false) }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        setContentView(R.layout.activity_main)

        WindowCompat.getInsetsController(window, window.decorView).apply {
            isAppearanceLightStatusBars = false
            isAppearanceLightNavigationBars = false
        }

        val rootContainer = findViewById<View>(R.id.rootContainer)
        ViewCompat.setOnApplyWindowInsetsListener(rootContainer) { view, insets ->
            val sysBars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            view.setPadding(sysBars.left, sysBars.top, sysBars.right, sysBars.bottom)
            insets
        }

        webView = findViewById(R.id.methylWebView)
        webView.setBackgroundColor(Color.parseColor("#080514"))
        statusBadge = findViewById(R.id.statusBadge)
        btnPerms = findViewById(R.id.btnEnableControl)

        val savedServer = prefs.getString("server_url", getString(R.string.default_server_url))
            .orEmpty()
            .trim()
            .ifBlank { getString(R.string.default_server_url) }
        apiClient = MethylApiClient(savedServer)

        voiceController = MethylVoiceController(
            context = this,
            onResult = { spoken ->
                runOnUiThread {
                    val escaped = JSONObject.quote(spoken)
                    webView.evaluateJavascript("window.onMethylVoiceText && window.onMethylVoiceText($escaped);", null)
                    updatePermissionSummary("Voice: $spoken")
                }
            },
            onState = { stateText ->
                runOnUiThread { updatePermissionSummary(stateText) }
            }
        )

        setupWebView(savedServer)
        setupControls()
        if (savedServer.isNotBlank()) {
            startRemotePollingLoop()
            checkForAppUpdate(silent = true)
        }
        lifecycleScope.launch(Dispatchers.IO) {
            MethylOfflineBrain.cleanupLegacyLocalModels(this@MainActivity)
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView(url: String) {
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = true
            cacheMode = WebSettings.LOAD_NO_CACHE
            mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        }
        webView.addJavascriptInterface(MethylNativeBridge(), "MethylNative")
        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean = false

            override fun onPageFinished(view: WebView?, loadedUrl: String?) {
                super.onPageFinished(view, loadedUrl)
                injectMobileUiPolish(view)
                syncJwtFromWebView()
            }

            override fun onReceivedError(view: WebView?, request: WebResourceRequest?, error: WebResourceError?) {
                if (request?.isForMainFrame == true) {
                    view?.loadDataWithBaseURL("https://methyl.local/", offlineFallbackHtml(), "text/html", "UTF-8", null)
                }
            }
        }
        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                filePathCallback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?
            ): Boolean {
                fileUploadCallback?.onReceiveValue(null)
                fileUploadCallback = filePathCallback
                fileChooserLauncher.launch("*/*")
                return true
            }
        }
        if (url.isNotBlank()) {
            webView.loadUrl(url)
        } else {
            webView.loadDataWithBaseURL("https://methyl.local/", offlineFallbackHtml(), "text/html", "UTF-8", null)
        }
    }

    private fun injectMobileUiPolish(view: WebView?) {
        if (view == null) return
        val js = """
            (function(){
              try {
                if (!document.getElementById('methylMobilePolishCss')) {
                  var st = document.createElement('style');
                  st.id = 'methylMobilePolishCss';
                  st.textContent =
                    '.topbar{height:46px!important;margin:4px 6px 0!important;padding:0 10px!important;border-radius:12px!important}' +
                    '.workspace{padding:4px 6px 6px!important;gap:6px!important}' +
                    '.chat-main{border-radius:12px!important}' +
                    '.chat-scroll{padding:12px 10px!important;gap:12px!important}' +
                    '.msg-row{gap:8px!important}' +
                    '.avatar{width:28px!important;height:28px!important;border-radius:8px!important;font-size:0.78rem!important}' +
                    '.bubble-user{padding:8px 12px!important;font-size:0.9rem!important;max-width:84%!important}' +
                    '.bubble-ai{padding:9px 12px!important;border-radius:14px!important}' +
                    '.thinking-row{gap:6px!important;font-size:0.8rem!important;white-space:nowrap!important}' +
                    '.sparkle{font-size:0.92rem!important}' +
                    '.typing-dots span{width:5px!important;height:5px!important;margin:0 1.5px!important}' +
                    '.composer-wrap{padding:4px 6px 8px!important}' +
                    '.composer-shell{padding:5px 8px!important;border-radius:26px!important;gap:6px!important}' +
                    '.composer{align-items:center!important;gap:6px!important}' +
                    '.attach-btn{width:34px!important;height:34px!important;min-width:34px!important;border-radius:50%!important;font-size:1rem!important}' +
                    '.composer textarea{font-size:0.92rem!important;padding:6px 2px!important;min-height:22px!important;max-height:110px!important;line-height:1.35!important;flex:1!important;min-width:0!important}' +
                    '.send-btn{width:36px!important;height:36px!important;min-width:36px!important;padding:0!important;border-radius:50%!important;font-size:1.05rem!important;display:grid!important;place-items:center!important}' +
                    '.chat-title-pill{display:none!important}';
                  document.head.appendChild(st);
                }
                var ta = document.getElementById('prompt');
                var sendBtn = document.getElementById('startBtn');
                if (ta) {
                  ta.setAttribute('placeholder', 'Ask Methyl...');
                  ta.setAttribute('rows', '1');
                  ta.style.height = 'auto';
                }
                if (sendBtn) {
                  sendBtn.textContent = '↑';
                  sendBtn.setAttribute('title', 'Send');
                }
                var comp = document.querySelector('.composer');
                if (comp && sendBtn) {
                  var mic = document.getElementById('micBtn');
                  if (!mic) {
                    mic = document.createElement('button');
                    mic.id = 'micBtn';
                    mic.className = 'attach-btn';
                    mic.textContent = '🎤';
                    mic.setAttribute('title', 'Voice');
                    mic.onclick = function() {
                      if (window.MethylNative && MethylNative.startVoice) MethylNative.startVoice();
                    };
                  }
                  if (mic.nextElementSibling !== sendBtn) {
                    comp.insertBefore(mic, sendBtn);
                  }
                }
                function fixThinking() {
                  var spans = document.querySelectorAll('.thinking-row span');
                  for (var i = 0; i < spans.length; i++) {
                    if (spans[i].children.length === 0 && /Methyl is thinking/i.test(spans[i].textContent || '')) {
                      spans[i].textContent = 'Thinking';
                    }
                  }
                }
                fixThinking();
                var scrollEl = document.getElementById('chatScroll');
                if (scrollEl && !window._methylThinkObs && typeof MutationObserver !== 'undefined') {
                  window._methylThinkObs = new MutationObserver(fixThinking);
                  window._methylThinkObs.observe(scrollEl, { childList: true, subtree: true, characterData: true });
                }
                var side = document.querySelector('.sidebar');
                var syncCard = document.querySelector('.sync-card');
                if (side && !document.getElementById('methylMobileControls')) {
                  var box = document.createElement('div');
                  box.id = 'methylMobileControls';
                  box.style.cssText = 'display:flex;flex-direction:column;gap:6px;';
                  var bPerm = document.createElement('button');
                  bPerm.className = 'hist-item';
                  bPerm.style.cssText = 'color:#e9d5ff;border:1px solid rgba(168,85,247,0.32);';
                  bPerm.textContent = '🛡 Phone Permissions';
                  bPerm.onclick = function(){ if (window.MethylNative && MethylNative.openPermissions) MethylNative.openPermissions(); };
                  var bSrv = document.createElement('button');
                  bSrv.className = 'hist-item';
                  bSrv.style.cssText = 'color:#c4b5fd;border:1px solid rgba(168,85,247,0.32);';
                  bSrv.textContent = '⚙ Server Settings';
                  bSrv.onclick = function(){ if (window.MethylNative && MethylNative.openServerSettings) MethylNative.openServerSettings(); };
                  box.appendChild(bPerm);
                  box.appendChild(bSrv);
                  if (syncCard && syncCard.parentNode === side) side.insertBefore(box, syncCard);
                  else side.appendChild(box);
                }
                if (typeof window.onMethylVoiceText !== 'function') {
                  window.onMethylVoiceText = function(spokenText) {
                    var el = document.getElementById('prompt');
                    if (!el || !spokenText) return;
                    el.value = spokenText;
                    if (typeof autoGrow === 'function') autoGrow(el);
                    window.methylNextInputFromVoice = true;
                    if (typeof sendMessage === 'function') sendMessage();
                  };
                }
              } catch (_e) {}
            })();
        """.trimIndent()
        view.evaluateJavascript(js, null)
    }

    private fun showServerSettingsDialog() {
        val wrap = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(44, 24, 44, 8)
        }
        val serverLabel = TextView(this).apply { text = "Methyl Online Server URL:" }
        val serverInput = EditText(this).apply { setText(apiClient.getBaseUrl()) }
        val ollamaLabel = TextView(this).apply {
            text = "Optional LAN Brain URL (Offline fallback):"
            setPadding(0, 20, 0, 0)
        }
        val ollamaInput = EditText(this).apply {
            setText(prefs.getString("ollama_url", ""))
        }
        wrap.addView(serverLabel)
        wrap.addView(serverInput)
        wrap.addView(ollamaLabel)
        wrap.addView(ollamaInput)

        AlertDialog.Builder(this)
            .setTitle("Methyl Server Settings")
            .setView(wrap)
            .setPositiveButton("Save & Reload") { _, _ ->
                val nextUrl = serverInput.text.toString().trim().ifBlank { getString(R.string.default_server_url) }
                val nextOllama = ollamaInput.text.toString().trim()
                prefs.edit().putString("server_url", nextUrl).putString("ollama_url", nextOllama).apply()
                apiClient.setBaseUrl(nextUrl)
                webView.loadUrl(nextUrl)
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun setupControls() {
        btnPerms.setOnClickListener { showPermissionPopupWizard() }

        val btnServer = findViewById<Button>(R.id.btnServerConfig)
        btnServer.setOnClickListener { showServerSettingsDialog() }
        btnServer.setOnLongClickListener {
            voiceController.stopSpeaking()
            val url = apiClient.getBaseUrl().ifBlank { getString(R.string.default_server_url) }
            webView.loadUrl(url)
            Toast.makeText(this, "Reloading online Methyl...", Toast.LENGTH_SHORT).show()
            true
        }
    }

    private fun hasPermission(perm: String): Boolean =
        ContextCompat.checkSelfPermission(this, perm) == PackageManager.PERMISSION_GRANTED

    private fun allRuntimePermissionsList(): Array<String> {
        val list = ArrayList<String>().apply {
            add(Manifest.permission.RECORD_AUDIO)
            add(Manifest.permission.CALL_PHONE)
            add(Manifest.permission.READ_CONTACTS)
            add(Manifest.permission.READ_PHONE_STATE)
            add(Manifest.permission.CAMERA)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                add(Manifest.permission.ANSWER_PHONE_CALLS)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                add(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
        return list.toTypedArray()
    }

    private fun countMissingRuntimePerms(): Int =
        allRuntimePermissionsList().count { !hasPermission(it) }

    private fun hasExactAlarmPerm(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return true
        val am = getSystemService(Context.ALARM_SERVICE) as AlarmManager
        return am.canScheduleExactAlarms()
    }

    private fun requestRuntimePermissionPopups() {
        runtimePermsLauncher.launch(allRuntimePermissionsList())
    }

    private fun showPermissionPopupWizard() {
        val runtimeOk = countMissingRuntimePerms() == 0
        val accOk = MethylAccessibilityService.isEnabled()
        val alarmOk = hasExactAlarmPerm()

        val msg = buildString {
            appendLine(if (runtimeOk) "✅ Mic, Call, Contacts, Camera: Allowed" else "❌ Mic, Call, Contacts, Camera: Popup se Allow karein")
            appendLine(if (accOk) "✅ Phone Control (Accessibility): ON" else "❌ Phone Control (Accessibility): Settings me ON karein")
            appendLine(if (alarmOk) "✅ Offline Scheduled Alarms: Allowed" else "❌ Offline Scheduled Alarms: Allow karein")
            if (!accOk) {
                appendLine("\nNote: Phone ko tap/scroll/control karne ke liye 'Settings → Accessibility → Methyl Phone Control' ON karna zaroori hai.")
            }
        }

        val builder = AlertDialog.Builder(this)
            .setTitle("🛡 Methyl Phone Permissions")
            .setMessage(msg.trim())

        if (!runtimeOk) {
            builder.setPositiveButton("Allow Mic & Call Popups") { _, _ ->
                requestRuntimePermissionPopups()
            }
        } else if (!accOk) {
            builder.setPositiveButton("Open Phone Control ON") { _, _ ->
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
        } else if (!alarmOk && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            builder.setPositiveButton("Allow Exact Alarms") { _, _ ->
                startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM))
            }
        } else {
            builder.setPositiveButton("Sab Ready Hai ✓", null)
        }

        if (!runtimeOk && !accOk) {
            builder.setNeutralButton("Accessibility Settings") { _, _ ->
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
        } else if (accOk && !alarmOk && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            builder.setNeutralButton("Allow Exact Alarms") { _, _ ->
                startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM))
            }
        }
        builder.setNegativeButton("Close", null)
        builder.show()
    }

    private fun syncJwtFromWebView() {
        webView.evaluateJavascript(
            "(function(){return JSON.stringify({t:localStorage.getItem('methyl_jwt')||'',u:localStorage.getItem('methyl_user')||'default'});})();"
        ) { raw ->
            runCatching {
                val unwrapped = JSONObject("{\"v\":$raw}").optString("v")
                val obj = JSONObject(unwrapped)
                val tok = obj.optString("t", "")
                val uid = obj.optString("u", "default")
                if (tok.isNotBlank()) currentJwtToken = tok
                if (uid.isNotBlank()) currentUserId = uid
            }
        }
    }

    private fun startRemotePollingLoop() {
        lifecycleScope.launch {
            var tick = 0
            while (isActive) {
                delay(2500)
                if (currentJwtToken.isBlank()) {
                    syncJwtFromWebView()
                    if (currentUserId.isBlank()) continue
                }

                // Bidirectional GitHub/server data sync (chats, TokenBrain, schedules) every 10s
                if (tick % 4 == 0) {
                    syncLocalAndRemoteData()
                }
                tick += 1

                val accService = MethylAccessibilityService.current() ?: continue
                val activeApp = accService.extractScreenContext().optString("package", "")
                val batches = runCatching {
                    apiClient.pollPendingBatches(currentJwtToken, currentUserId, activeApp)
                }.getOrDefault(emptyList())

                for (batch in batches) {
                    if (batch.speak.isNotBlank()) voiceController.speak(batch.speak)
                    val (ok, detail) = if (batch.requiresConfirm) {
                        false to "Confirmation needed on phone screen"
                    } else {
                        accService.executeActions(batch.actions)
                    }
                    apiClient.ackExecution(currentJwtToken, currentUserId, batch.batchId, ok, detail, activeApp)
                }
            }
        }
    }

    private suspend fun syncLocalAndRemoteData() {
        val offlineAcks = MethylScheduleStore.popPendingAcks(this@MainActivity)
        for (ack in offlineAcks) {
            apiClient.ackSchedule(currentJwtToken, currentUserId, ack)
        }
        val pending = MethylOfflineBrain.peekPendingSyncPayload(this@MainActivity)
        val pendingTurns = pending.optJSONArray("turns")?.length() ?: 0
        val pendingScheds = pending.optJSONArray("schedules")?.length() ?: 0

        val pack = if (pendingTurns > 0 || pendingScheds > 0) {
            apiClient.pushSyncData(currentJwtToken, currentUserId, pending)?.also {
                MethylOfflineBrain.clearSyncedPayloadCount(this@MainActivity, pendingTurns, pendingScheds)
            }
        } else {
            apiClient.fetchOfflinePack(currentJwtToken, currentUserId)
        }

        pack?.let {
            it.optJSONObject("schedules")?.let { scheds -> MethylScheduleStore.syncFromServerDoc(this@MainActivity, scheds) }
            it.optJSONObject("token_brain")?.let { tb -> MethylOfflineBrain.saveTokenBrain(this@MainActivity, tb) }
            it.optJSONArray("recent_memory")?.let { mem -> MethylOfflineBrain.saveRecentMemory(this@MainActivity, mem) }
        }
    }

    private fun currentAppVersionCode(): Long {
        return runCatching {
            val info = packageManager.getPackageInfo(packageName, 0)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode
            else @Suppress("DEPRECATION") info.versionCode.toLong()
        }.getOrDefault(1L)
    }

    private fun checkForAppUpdate(silent: Boolean) {
        lifecycleScope.launch {
            val info = apiClient.checkAppUpdate()
            if (info == null) {
                if (!silent) {
                    Toast.makeText(this@MainActivity, "Server reachable nahi hai — update online aate hi milega.", Toast.LENGTH_SHORT).show()
                }
                return@launch
            }
            val remoteCode = info.optLong("version_code", 0L)
            val remoteName = info.optString("version_name", "Latest")
            val apkAvailable = info.optBoolean("apk_available", false)
            val downloadUrl = info.optString("download_url", "/api/app/download")
            val localCode = currentAppVersionCode()

            if (remoteCode > localCode && apkAvailable) {
                AlertDialog.Builder(this@MainActivity)
                    .setTitle("Methyl v$remoteName Update Ready")
                    .setMessage("Naya Methyl app update available hai (v$remoteName). Abhi download karke update karein?")
                    .setPositiveButton("Update Karein") { _, _ ->
                        downloadAndInstallApk(downloadUrl)
                    }
                    .setNegativeButton("Baad Me", null)
                    .show()
            } else if (!silent) {
                Toast.makeText(this@MainActivity, "Aapke paas latest Methyl v$remoteName already hai!", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun downloadAndInstallApk(downloadUrl: String) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !packageManager.canRequestPackageInstalls()) {
            AlertDialog.Builder(this)
                .setTitle("Install Permission Chahiye")
                .setMessage("App ko khud update karne ke liye 'Allow from this source' ON karein, phir dubara Update dabayein.")
                .setPositiveButton("Settings Kholein") { _, _ ->
                    startActivity(
                        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))
                    )
                }
                .setNegativeButton("Cancel", null)
                .show()
            return
        }
        Toast.makeText(this, "Methyl update download ho raha hai...", Toast.LENGTH_SHORT).show()
        lifecycleScope.launch {
            val destFile = File(cacheDir, "Methyl-update.apk")
            val ok = apiClient.downloadApkToFile(downloadUrl, destFile)
            if (!ok) {
                Toast.makeText(this@MainActivity, "Update download fail hua — dubara try karein.", Toast.LENGTH_SHORT).show()
                return@launch
            }
            val apkUri = FileProvider.getUriForFile(this@MainActivity, "$packageName.fileprovider", destFile)
            val installIntent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(apkUri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(installIntent)
        }
    }

    private fun updatePermissionSummary(note: String? = null) {
        val accOk = MethylAccessibilityService.isEnabled()
        val runtimeOk = countMissingRuntimePerms() == 0
        val alarmOk = hasExactAlarmPerm()
        val readyCount = (if (runtimeOk) 1 else 0) + (if (accOk) 1 else 0) + (if (alarmOk) 1 else 0)

        btnPerms.text = if (readyCount == 3) "🛡 Ready ✓" else "🛡 Perms ($readyCount/3)"
        val base = if (accOk) "● Phone ON" else "● Phone OFF"
        statusBadge.setTextColor(Color.parseColor(if (accOk) "#34D399" else "#FBBF24"))
        statusBadge.text = if (note.isNullOrBlank()) base else "$base • $note"
    }

    private fun offlineFallbackHtml(): String = """
        <!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
        <style>
        *{box-sizing:border-box}
        body{margin:0;background:#080514;color:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;display:flex;flex-direction:column;height:100vh}
        .log{flex:1;overflow-y:auto;padding:20px 14px;display:flex;flex-direction:column;gap:16px}
        .msg{padding:13px 16px;border-radius:16px;max-width:85%;font-size:15px;line-height:1.6;white-space:pre-wrap;word-break:break-word;box-shadow:0 2px 10px rgba(0,0,0,0.28)}
        .u{align-self:flex-end;background:linear-gradient(135deg,#6d28d9,#7c3aed);color:#ffffff;border-bottom-right-radius:4px}
        .a{align-self:flex-start;background:#191136;border:1px solid #3b2a6e;color:#f1f5f9;border-bottom-left-radius:4px}
        .bar{display:flex;gap:6px;margin:6px 8px 10px;padding:6px 8px;background:#130d26;border:1px solid #472a85;border-radius:26px;align-items:center}
        input{flex:1;min-width:0;background:transparent;border:none;color:#fff;padding:7px 8px;font-size:15px;outline:none}
        button{flex-shrink:0;width:36px;height:36px;border:none;border-radius:50%;color:#fff;font-weight:800;font-size:17px;display:grid;place-items:center;background:linear-gradient(90deg,#38bdf8,#8b5cf6,#ec4899)}
        .mic{background:#1e143d;border:1px solid #472a85;font-size:15px}
        </style></head><body>
        <div id="log" class="log"></div>
        <div class="bar">
          <input id="inp" placeholder="Ask Methyl..." onkeydown="if(event.key==='Enter'){sendOff(false);}" />
          <button class="mic" onclick="MethylNative.startVoice()">🎤</button>
          <button onclick="sendOff(false)">↑</button>
        </div>
        <script>
        var pendingNode=null;
        var STORE_KEY='methyl_local_msgs_v1';
        function cleanTxt(t){return String(t||'').replace(/\\n/g,'\n').trim();}
        function saveHistory(){
          try{
            var items=[];
            document.querySelectorAll('#log .msg').forEach(function(n){
              if(n===pendingNode)return;
              items.push({c:n.classList.contains('u')?'u':'a',t:n.textContent});
            });
            localStorage.setItem(STORE_KEY,JSON.stringify(items.slice(-40)));
          }catch(_e){}
        }
        function add(cls,t,skipSave){
          var d=document.createElement('div');
          d.className='msg '+cls;
          d.textContent=cleanTxt(t);
          document.getElementById('log').appendChild(d);
          d.scrollIntoView({behavior:'smooth'});
          if(!skipSave)saveHistory();
          return d;
        }
        (function loadSaved(){
          try{
            var raw=localStorage.getItem(STORE_KEY);
            if(raw){
              JSON.parse(raw).forEach(function(it){if(it&&it.t)add(it.c==='u'?'u':'a',it.t,true);});
            }
          }catch(_e){}
        })();
        window.clearMethylChat=function(){
          pendingNode=null;
          document.getElementById('log').innerHTML='';
          try{localStorage.removeItem(STORE_KEY);}catch(_e){}
        };
        function sendOff(fromVoice){
          var el=document.getElementById('inp');var t=el.value.trim();if(!t)return;
          el.value='';add('u',t);
          if(window.MethylNative&&MethylNative.requestOfflineReplyWithMode){
            pendingNode=add('a','Thinking...',true);
            MethylNative.requestOfflineReplyWithMode(t,!!fromVoice);
          }else if(window.MethylNative&&MethylNative.requestOfflineReply){
            pendingNode=add('a','Thinking...',true);
            MethylNative.requestOfflineReply(t);
          }else{
            add('a',MethylNative.handleOfflinePrompt(t));
          }
        }
        window.onMethylOfflineReply=function(r){
          var txt=cleanTxt(r);
          if(pendingNode){pendingNode.textContent=txt;pendingNode.scrollIntoView({behavior:'smooth'});pendingNode=null;saveHistory();}
          else{add('a',txt);}
        };
        window.onMethylVoiceText=function(s){document.getElementById('inp').value=s;sendOff(true);};
        </script></body></html>
    """.trimIndent()

    override fun onResume() {
        super.onResume()
        updatePermissionSummary()
        syncJwtFromWebView()
        if (!promptedPermsThisSession && (countMissingRuntimePerms() > 0 || !MethylAccessibilityService.isEnabled())) {
            promptedPermsThisSession = true
            showPermissionPopupWizard()
        }
    }

    override fun onDestroy() {
        voiceController.destroy()
        super.onDestroy()
    }
}
