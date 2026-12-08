package com.methyl.assistant

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.view.View
import android.view.inputmethod.EditorInfo
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import com.methyl.assistant.network.MethylApiClient
import com.methyl.assistant.scheduler.MethylScheduleStore
import com.methyl.assistant.service.MethylAccessibilityService
import com.methyl.assistant.voice.MethylVoiceController
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONObject

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private lateinit var statusBadge: TextView
    private lateinit var commandInput: EditText
    private lateinit var apiClient: MethylApiClient
    private lateinit var voiceController: MethylVoiceController

    private var fileUploadCallback: ValueCallback<Array<Uri>>? = null
    private var currentJwtToken: String = ""
    private var currentUserId: String = "default"

    private val prefs by lazy { getSharedPreferences("methyl_prefs", MODE_PRIVATE) }

    private val micPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { granted ->
        if (granted[Manifest.permission.RECORD_AUDIO] == true) {
            voiceController.startListening()
        } else {
            Toast.makeText(this, "Mic permission chahiye voice command ke liye.", Toast.LENGTH_SHORT).show()
        }
    }

    private val fileChooserLauncher = registerForActivityResult(
        ActivityResultContracts.GetContent()
    ) { uri ->
        val cb = fileUploadCallback
        fileUploadCallback = null
        if (uri != null) cb?.onReceiveValue(arrayOf(uri)) else cb?.onReceiveValue(null)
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
        commandInput = findViewById(R.id.voicePreviewInput)

        val savedServer = prefs.getString("server_url", getString(R.string.default_server_url)).orEmpty()
        apiClient = MethylApiClient(savedServer)

        voiceController = MethylVoiceController(
            context = this,
            onResult = { spoken ->
                runOnUiThread {
                    commandInput.setText(spoken)
                    executeVoiceOrTextCommand(spoken)
                }
            },
            onState = { stateText ->
                runOnUiThread { updateStatusBadge(stateText) }
            }
        )

        setupWebView(savedServer)
        setupControls()
        startRemotePollingLoop()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView(url: String) {
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = true
            mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        }
        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean = false

            override fun onPageFinished(view: WebView?, loadedUrl: String?) {
                super.onPageFinished(view, loadedUrl)
                syncJwtFromWebView()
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
        webView.loadUrl(url)
    }

    private fun setupControls() {
        findViewById<Button>(R.id.btnEnableControl).setOnClickListener {
            if (MethylAccessibilityService.isEnabled()) {
                Toast.makeText(this, "Methyl Phone Control already ON hai ✓", Toast.LENGTH_SHORT).show()
            } else {
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
        }

        findViewById<Button>(R.id.btnServerConfig).setOnClickListener {
            val input = EditText(this).apply { setText(apiClient.getBaseUrl()) }
            AlertDialog.Builder(this)
                .setTitle("Methyl Server URL")
                .setMessage("Apna Render / local backend URL daalein:")
                .setView(input)
                .setPositiveButton("Save") { _, _ ->
                    val nextUrl = input.text.toString().trim().ifEmpty { getString(R.string.default_server_url) }
                    prefs.edit().putString("server_url", nextUrl).apply()
                    apiClient.setBaseUrl(nextUrl)
                    webView.loadUrl(nextUrl)
                }
                .setNegativeButton("Cancel", null)
                .show()
        }

        findViewById<Button>(R.id.btnRunCommand).setOnClickListener {
            val cmd = commandInput.text.toString().trim()
            if (cmd.isNotEmpty()) executeVoiceOrTextCommand(cmd)
        }

        commandInput.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_SEND) {
                val cmd = commandInput.text.toString().trim()
                if (cmd.isNotEmpty()) executeVoiceOrTextCommand(cmd)
                true
            } else false
        }

        findViewById<Button>(R.id.btnSpeak).setOnClickListener {
            syncJwtFromWebView()
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                voiceController.startListening()
            } else {
                val perms = ArrayList<String>().apply {
                    add(Manifest.permission.RECORD_AUDIO)
                    add(Manifest.permission.CALL_PHONE)
                    add(Manifest.permission.READ_CONTACTS)
                    add(Manifest.permission.READ_PHONE_STATE)
                    if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
                        add(Manifest.permission.ANSWER_PHONE_CALLS)
                    }
                }
                micPermissionLauncher.launch(perms.toTypedArray())
            }
        }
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

    private fun executeVoiceOrTextCommand(command: String) {
        syncJwtFromWebView()
        val accService = MethylAccessibilityService.current()
        val screenCtx = accService?.extractScreenContext() ?: JSONObject()

        updateStatusBadge("Planning: $command")
        lifecycleScope.launch {
            runCatching {
                apiClient.sendPhoneCommand(currentJwtToken, currentUserId, command, screenCtx)
            }.onSuccess { res ->
                // Save scheduled task / incoming call rule into offline local phone storage immediately
                res.scheduledTask?.let { MethylScheduleStore.upsertTaskAndArm(this@MainActivity, it) }
                res.callRule?.let { MethylScheduleStore.saveCallRule(this@MainActivity, it) }
                if (res.speak.isNotBlank()) {
                    voiceController.speak(res.speak)
                    updateStatusBadge(res.speak)
                }
                if (res.actions.isNotEmpty()) {
                    if (accService == null) {
                        Toast.makeText(
                            this@MainActivity,
                            "Phone actions chalane ke liye 'Phone Access' button se Accessibility ON karein.",
                            Toast.LENGTH_LONG
                        ).show()
                        return@onSuccess
                    }
                    if (res.requiresConfirm) {
                        AlertDialog.Builder(this@MainActivity)
                            .setTitle("Confirm Action")
                            .setMessage("Kya main yeh action chalau?\n$command")
                            .setPositiveButton("Haan, Chalao") { _, _ -> accService.executeActions(res.actions) }
                            .setNegativeButton("Cancel", null)
                            .show()
                    } else {
                        accService.executeActions(res.actions)
                    }
                }
            }.onFailure { err ->
                updateStatusBadge("Error: ${err.message}")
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

                // Periodically sync GitHub schedules into offline AlarmManager + flush offline acks
                if (tick % 4 == 0) {
                    val offlineAcks = MethylScheduleStore.popPendingAcks(this@MainActivity)
                    for (ack in offlineAcks) {
                        apiClient.ackSchedule(currentJwtToken, currentUserId, ack)
                    }
                    apiClient.fetchSchedules(currentJwtToken, currentUserId)?.let { doc ->
                        MethylScheduleStore.syncFromServerDoc(this@MainActivity, doc)
                    }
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

    private fun updateStatusBadge(note: String? = null) {
        val enabled = MethylAccessibilityService.isEnabled()
        val base = if (enabled) "● Phone ON" else "● Phone OFF"
        statusBadge.setTextColor(Color.parseColor(if (enabled) "#34D399" else "#FBBF24"))
        statusBadge.text = if (note.isNullOrBlank()) base else "$base • $note"
    }

    override fun onResume() {
        super.onResume()
        updateStatusBadge()
        syncJwtFromWebView()
    }

    override fun onDestroy() {
        voiceController.destroy()
        super.onDestroy()
    }
}
