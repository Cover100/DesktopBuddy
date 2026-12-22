package com.cover100.buddy

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.webkit.CookieManager
import android.webkit.DownloadListener
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var rootContainer: FrameLayout
    private lateinit var webView: WebView
    private lateinit var loadingBar: ProgressBar
    private lateinit var offlineOverlay: ScrollView
    private lateinit var offlineStatus: TextView
    private lateinit var btnRetry: Button
    private lateinit var btnUseDiscovered: Button
    private lateinit var btnUseFallbackIp: Button
    private lateinit var inputServerUrl: EditText
    private lateinit var textUrlError: TextView
    private lateinit var btnSaveConnect: Button
    private lateinit var btnResetDefault: Button

    private lateinit var nsdResolver: BuddyNsdResolver
    private val ioExecutor = Executors.newSingleThreadExecutor()

    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    private var currentServerUrl: String = BuddyUrlConfig.DEFAULT_URL
    private var discoveredUrl: String? = null
    private var mainFrameFailed = false
    private var autoSwitchedFromMdns = false

    private val fileChooserLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val callback = filePathCallback
        filePathCallback = null
        if (callback == null) return@registerForActivityResult

        if (result.resultCode != RESULT_OK || result.data == null) {
            callback.onReceiveValue(null)
            return@registerForActivityResult
        }

        val data = result.data
        val uris = buildList {
            data?.clipData?.let { clip ->
                for (i in 0 until clip.itemCount) {
                    clip.getItemAt(i)?.uri?.let { add(it) }
                }
            }
            if (isEmpty()) {
                data?.data?.let { add(it) }
            }
        }
        callback.onReceiveValue(if (uris.isEmpty()) null else uris.toTypedArray())
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // Keep screen awake during workouts while Buddy is in the foreground.
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        // Edge-to-edge with Theme G light status & navigation bars and dark system icons.
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val insetsController = WindowInsetsControllerCompat(window, window.decorView)
        insetsController.isAppearanceLightStatusBars = true
        insetsController.isAppearanceLightNavigationBars = true

        setContentView(R.layout.activity_main)

        bindViews()
        applySafeAreaInsets()
        nsdResolver = BuddyNsdResolver(this)
        currentServerUrl = loadSavedServerUrl()

        configureWebView()
        configureOfflineControls()
        configureBackNavigation()

        loadServer(currentServerUrl)
        handleShortcutIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleShortcutIntent(intent)
    }

    override fun onDestroy() {
        nsdResolver.stop()
        filePathCallback?.onReceiveValue(null)
        filePathCallback = null
        ioExecutor.shutdownNow()
        webView.removeJavascriptInterface(JS_BRIDGE_NAME)
        webView.destroy()
        super.onDestroy()
    }

    private fun bindViews() {
        rootContainer = findViewById(R.id.root_container)
        webView = findViewById(R.id.webview)
        loadingBar = findViewById(R.id.loading_bar)
        offlineOverlay = findViewById(R.id.offline_overlay)
        offlineStatus = findViewById(R.id.offline_status)
        btnRetry = findViewById(R.id.btn_retry)
        btnUseDiscovered = findViewById(R.id.btn_use_discovered)
        btnUseFallbackIp = findViewById(R.id.btn_use_fallback_ip)
        inputServerUrl = findViewById(R.id.input_server_url)
        textUrlError = findViewById(R.id.text_url_error)
        btnSaveConnect = findViewById(R.id.btn_save_connect)
        btnResetDefault = findViewById(R.id.btn_reset_default)
    }

    private fun applySafeAreaInsets() {
        ViewCompat.setOnApplyWindowInsetsListener(rootContainer) { view, windowInsets ->
            val insets = windowInsets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            view.setPadding(insets.left, insets.top, insets.right, insets.bottom)
            windowInsets
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        val settings = webView.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.databaseEnabled = true
        settings.useWideViewPort = true
        settings.loadWithOverviewMode = true
        settings.allowFileAccess = false
        settings.allowContentAccess = true
        settings.mediaPlaybackRequiresUserGesture = false
        settings.mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE

        val cookieManager = CookieManager.getInstance()
        cookieManager.setAcceptCookie(true)
        cookieManager.setAcceptThirdPartyCookies(webView, true)

        webView.addJavascriptInterface(BuddyDownloadBridge(), JS_BRIDGE_NAME)

        webView.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                mainFrameFailed = false
                loadingBar.visibility = View.VISIBLE
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                loadingBar.visibility = View.GONE
                if (!mainFrameFailed) {
                    offlineOverlay.visibility = View.GONE
                    webView.visibility = View.VISIBLE
                    nsdResolver.stop()
                    injectBlobDownloadHook()
                    CookieManager.getInstance().flush()
                }
            }

            override fun onReceivedError(
                view: WebView?,
                request: WebResourceRequest?,
                error: WebResourceError?
            ) {
                if (request?.isForMainFrame == true) {
                    mainFrameFailed = true
                    onMainFrameUnreachable()
                }
            }

            override fun onReceivedHttpError(
                view: WebView?,
                request: WebResourceRequest?,
                errorResponse: WebResourceResponse?
            ) {
                val status = errorResponse?.statusCode ?: return
                if (request?.isForMainFrame == true && status >= 500) {
                    mainFrameFailed = true
                    onMainFrameUnreachable()
                }
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                callback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?
            ): Boolean {
                // Ensure any previous unresolved callback is cancelled cleanly.
                filePathCallback?.onReceiveValue(null)
                filePathCallback = callback

                val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    // Use */* so Samsung My Files never greys out .json backups or .bin firmware files.
                    type = "*/*"
                    if (fileChooserParams?.mode == FileChooserParams.MODE_OPEN_MULTIPLE) {
                        putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                    }
                }
                return try {
                    fileChooserLauncher.launch(intent)
                    true
                } catch (_: Exception) {
                    filePathCallback?.onReceiveValue(null)
                    filePathCallback = null
                    Toast.makeText(
                        this@MainActivity,
                        R.string.file_picker_unavailable,
                        Toast.LENGTH_SHORT
                    ).show()
                    false
                }
            }
        }

        webView.setDownloadListener(
            DownloadListener { url, _, contentDisposition, mimetype, _ ->
                handleDownload(url, contentDisposition, mimetype)
            }
        )
    }

    private fun configureOfflineControls() {
        btnRetry.setOnClickListener {
            autoSwitchedFromMdns = false
            loadServer(currentServerUrl)
        }

        btnUseDiscovered.setOnClickListener {
            val resolved = discoveredUrl ?: return@setOnClickListener
            saveServerUrl(resolved)
            loadServer(resolved)
        }

        btnUseFallbackIp.setOnClickListener {
            saveServerUrl(BuddyUrlConfig.FALLBACK_IP_URL)
            loadServer(BuddyUrlConfig.FALLBACK_IP_URL)
        }

        btnSaveConnect.setOnClickListener {
            submitCustomUrl(inputServerUrl.text?.toString())
        }

        inputServerUrl.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_GO || actionId == EditorInfo.IME_ACTION_DONE) {
                submitCustomUrl(inputServerUrl.text?.toString())
                true
            } else {
                false
            }
        }

        btnResetDefault.setOnClickListener {
            autoSwitchedFromMdns = false
            saveServerUrl(BuddyUrlConfig.DEFAULT_URL)
            loadServer(BuddyUrlConfig.DEFAULT_URL)
        }
    }

    private fun configureBackNavigation() {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (webView.visibility == View.VISIBLE && webView.canGoBack()) {
                    webView.goBack()
                } else {
                    isEnabled = false
                    onBackPressedDispatcher.onBackPressed()
                }
            }
        })
    }

    private fun submitCustomUrl(rawInput: String?) {
        val normalized = BuddyUrlConfig.normalizeUrl(rawInput)
        if (normalized == null) {
            textUrlError.visibility = View.VISIBLE
            return
        }
        textUrlError.visibility = View.GONE
        autoSwitchedFromMdns = false
        saveServerUrl(normalized)
        loadServer(normalized)
    }

    private fun loadServer(url: String) {
        currentServerUrl = url
        mainFrameFailed = false
        textUrlError.visibility = View.GONE
        offlineOverlay.visibility = View.GONE
        webView.visibility = View.VISIBLE
        loadingBar.visibility = View.VISIBLE
        inputServerUrl.setText(url)
        webView.loadUrl(url)
    }

    private fun onMainFrameUnreachable() {
        loadingBar.visibility = View.GONE
        webView.visibility = View.INVISIBLE
        offlineOverlay.visibility = View.VISIBLE
        inputServerUrl.setText(currentServerUrl)
        offlineStatus.text = getString(R.string.offline_current_url_fmt, currentServerUrl)
        offlineStatus.visibility = View.VISIBLE

        btnUseFallbackIp.visibility =
            if (currentServerUrl.equals(BuddyUrlConfig.FALLBACK_IP_URL, ignoreCase = true)) {
                View.GONE
            } else {
                View.VISIBLE
            }

        if (discoveredUrl != null && !discoveredUrl.equals(currentServerUrl, ignoreCase = true)) {
            btnUseDiscovered.text = getString(R.string.offline_discovered_fmt, discoveredUrl)
            btnUseDiscovered.visibility = View.VISIBLE
        } else {
            btnUseDiscovered.visibility = View.GONE
        }

        // If .local mDNS failed, run NsdManager discovery for _http._tcp. "buddy" automatically.
        if (BuddyUrlConfig.isMdnsUrl(currentServerUrl)) {
            offlineStatus.text = getString(R.string.offline_searching_mdns)
            nsdResolver.discover(
                onResolved = { resolvedUrl ->
                    discoveredUrl = resolvedUrl
                    if (!autoSwitchedFromMdns && !resolvedUrl.equals(currentServerUrl, ignoreCase = true)) {
                        autoSwitchedFromMdns = true
                        loadServer(resolvedUrl)
                    } else {
                        btnUseDiscovered.text = getString(R.string.offline_discovered_fmt, resolvedUrl)
                        btnUseDiscovered.visibility = View.VISIBLE
                        offlineStatus.text = getString(R.string.offline_current_url_fmt, currentServerUrl)
                    }
                },
                onNotFound = {
                    offlineStatus.text = getString(R.string.offline_current_url_fmt, currentServerUrl)
                }
            )
        }
    }

    private fun handleShortcutIntent(intent: Intent?) {
        if (intent?.action == ACTION_SERVER_SETTINGS) {
            showServerAddressDialog()
        }
    }

    private fun showServerAddressDialog() {
        val paddingPx = (20 * resources.displayMetrics.density).toInt()
        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(paddingPx, paddingPx / 2, paddingPx, 0)
        }
        val input = EditText(this).apply {
            setText(currentServerUrl)
            hint = getString(R.string.offline_server_hint)
            setSingleLine(true)
            setSelection(text.length)
        }
        container.addView(input)

        AlertDialog.Builder(this)
            .setTitle(R.string.dialog_server_title)
            .setView(container)
            .setPositiveButton(R.string.offline_save_connect) { _, _ ->
                val normalized = BuddyUrlConfig.normalizeUrl(input.text?.toString())
                if (normalized != null) {
                    autoSwitchedFromMdns = false
                    saveServerUrl(normalized)
                    loadServer(normalized)
                } else {
                    Toast.makeText(this, R.string.offline_invalid_url, Toast.LENGTH_SHORT).show()
                }
            }
            .setNeutralButton(R.string.offline_reset_default) { _, _ ->
                autoSwitchedFromMdns = false
                saveServerUrl(BuddyUrlConfig.DEFAULT_URL)
                loadServer(BuddyUrlConfig.DEFAULT_URL)
            }
            .setNegativeButton(R.string.dialog_cancel, null)
            .show()
    }

    /**
     * Injects a lightweight hook around HTMLAnchorElement.prototype.click so blob: and data:
     * exports created by the SPA's dl() are captured with their exact download filename before
     * URL.revokeObjectURL() runs.
     */
    private fun injectBlobDownloadHook() {
        val js = """
            (function() {
              if (window.__buddyDlHooked || !window.$JS_BRIDGE_NAME) return;
              window.__buddyDlHooked = true;
              var origClick = HTMLAnchorElement.prototype.click;
              HTMLAnchorElement.prototype.click = function() {
                try {
                  var href = this.getAttribute('href') || this.href || '';
                  if (href.indexOf('blob:') === 0 || href.indexOf('data:') === 0) {
                    var name = this.getAttribute('download') || '';
                    if (href.indexOf('data:') === 0) {
                      window.$JS_BRIDGE_NAME.saveBase64File(name, '', href);
                      return;
                    }
                    fetch(href).then(function(r) { return r.blob(); }).then(function(blob) {
                      var reader = new FileReader();
                      reader.onloadend = function() {
                        if (typeof reader.result === 'string') {
                          window.$JS_BRIDGE_NAME.saveBase64File(name, blob.type || '', reader.result);
                        }
                      };
                      reader.readAsDataURL(blob);
                    }).catch(function() {
                      origClick.call(this);
                    }.bind(this));
                    return;
                  }
                } catch (e) {}
                return origClick.apply(this, arguments);
              };
            })();
        """.trimIndent()
        webView.evaluateJavascript(js, null)
    }

    private fun handleDownload(url: String, contentDisposition: String?, mimeType: String?) {
        val inferredName = DownloadHelper.inferFilenameFromHeaders(url, contentDisposition, mimeType)

        if (DownloadHelper.isDataUrl(url)) {
            val parsed = DownloadHelper.parseDataUrl(url)
            val bytes = parsed?.let { DownloadHelper.decodeDataUrlBytes(it) }
            if (bytes != null) {
                persistDownloadAsync(bytes, inferredName, parsed.mimeType)
            } else {
                showDownloadFailed()
            }
            return
        }

        if (DownloadHelper.isBlobUrl(url)) {
            val quotedUrl = JSONObject.quote(url)
            val quotedName = JSONObject.quote(inferredName)
            val quotedMime = JSONObject.quote(mimeType.orEmpty())
            val js = """
                (function() {
                  fetch($quotedUrl).then(function(r) { return r.blob(); }).then(function(blob) {
                    var reader = new FileReader();
                    reader.onloadend = function() {
                      if (typeof reader.result === 'string' && window.$JS_BRIDGE_NAME) {
                        window.$JS_BRIDGE_NAME.saveBase64File($quotedName, blob.type || $quotedMime, reader.result);
                      }
                    };
                    reader.readAsDataURL(blob);
                  });
                })();
            """.trimIndent()
            webView.evaluateJavascript(js, null)
            return
        }

        // Standard http:// or https:// LAN download (works reliably even on .local hostnames).
        val cookies = CookieManager.getInstance().getCookie(url)
        ioExecutor.execute {
            try {
                val conn = (URL(url).openConnection() as HttpURLConnection).apply {
                    connectTimeout = 10_000
                    readTimeout = 20_000
                    if (!cookies.isNullOrBlank()) {
                        setRequestProperty("Cookie", cookies)
                    }
                }
                val bytes = conn.inputStream.use { it.readBytes() }
                val finalDisposition = conn.getHeaderField("Content-Disposition") ?: contentDisposition
                val finalMime = conn.contentType ?: mimeType
                val finalName = DownloadHelper.inferFilenameFromHeaders(url, finalDisposition, finalMime)
                val saved = DownloadHelper.saveBytesToDownloads(this, bytes, finalName, finalMime)
                runOnUiThread {
                    if (saved != null) {
                        Toast.makeText(
                            this,
                            getString(R.string.download_saved_fmt, saved),
                            Toast.LENGTH_LONG
                        ).show()
                    } else {
                        showDownloadFailed()
                    }
                }
            } catch (_: Exception) {
                runOnUiThread { showDownloadFailed() }
            }
        }
    }

    private fun persistDownloadAsync(bytes: ByteArray, fileName: String?, mimeType: String?) {
        ioExecutor.execute {
            val saved = DownloadHelper.saveBytesToDownloads(this, bytes, fileName, mimeType)
            runOnUiThread {
                if (saved != null) {
                    Toast.makeText(
                        this,
                        getString(R.string.download_saved_fmt, saved),
                        Toast.LENGTH_LONG
                    ).show()
                } else {
                    showDownloadFailed()
                }
            }
        }
    }

    private fun showDownloadFailed() {
        Toast.makeText(this, R.string.download_failed, Toast.LENGTH_SHORT).show()
    }

    private fun loadSavedServerUrl(): String {
        val prefs = getSharedPreferences(BuddyUrlConfig.PREFS_NAME, MODE_PRIVATE)
        val saved = prefs.getString(BuddyUrlConfig.KEY_SERVER_URL, null)
        return BuddyUrlConfig.normalizeUrl(saved) ?: BuddyUrlConfig.DEFAULT_URL
    }

    private fun saveServerUrl(url: String) {
        val normalized = BuddyUrlConfig.normalizeUrl(url) ?: return
        getSharedPreferences(BuddyUrlConfig.PREFS_NAME, MODE_PRIVATE)
            .edit()
            .putString(BuddyUrlConfig.KEY_SERVER_URL, normalized)
            .apply()
    }

    private inner class BuddyDownloadBridge {
        @JavascriptInterface
        fun saveBase64File(filename: String?, mimeType: String?, dataUrlOrBase64: String?) {
            if (dataUrlOrBase64.isNullOrBlank()) {
                runOnUiThread { showDownloadFailed() }
                return
            }
            val parsed = DownloadHelper.parseDataUrl(dataUrlOrBase64)
            val effectiveMime = mimeType?.takeIf { it.isNotBlank() } ?: parsed?.mimeType
            val bytes = if (parsed != null) {
                DownloadHelper.decodeDataUrlBytes(parsed)
            } else {
                DownloadHelper.decodeBase64Payload(dataUrlOrBase64)
            }
            if (bytes == null) {
                runOnUiThread { showDownloadFailed() }
                return
            }
            persistDownloadAsync(bytes, filename, effectiveMime)
        }
    }

    companion object {
        const val ACTION_SERVER_SETTINGS = "com.cover100.buddy.ACTION_SERVER_SETTINGS"
        private const val JS_BRIDGE_NAME = "BuddyAndroid"
    }
}
