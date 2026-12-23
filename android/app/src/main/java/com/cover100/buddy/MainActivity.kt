package com.cover100.buddy

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.LinearLayout
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.webkit.WebViewAssetLoader
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var rootContainer: LinearLayout
    private lateinit var topInsetSpacer: View
    private lateinit var bottomInsetSpacer: View
    private lateinit var webView: WebView
    private lateinit var formStore: FormStore
    private lateinit var assetLoader: WebViewAssetLoader

    private val ioExecutor = Executors.newSingleThreadExecutor()
    private var filePathCallback: ValueCallback<Array<Uri>>? = null

    private val fileChooserLauncher =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            val callback = filePathCallback
            filePathCallback = null
            if (callback == null) return@registerForActivityResult

            val uris = if (result.resultCode == Activity.RESULT_OK) {
                val data = result.data
                val clip = data?.clipData
                when {
                    clip != null && clip.itemCount > 0 ->
                        Array(clip.itemCount) { idx -> clip.getItemAt(idx).uri }
                    data?.data != null -> arrayOf(data.data!!)
                    else -> null
                }
            } else {
                null
            }
            callback.onReceiveValue(uris)
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        setContentView(R.layout.activity_main)

        WindowInsetsControllerCompat(window, window.decorView).apply {
            isAppearanceLightStatusBars = true
            isAppearanceLightNavigationBars = true
        }

        rootContainer = findViewById(R.id.root_container)
        topInsetSpacer = findViewById(R.id.top_inset_spacer)
        bottomInsetSpacer = findViewById(R.id.bottom_inset_spacer)
        webView = findViewById(R.id.webview)

        formStore = FormStore(filesDir)
        assetLoader = WebViewAssetLoader.Builder()
            .setDomain(FormAssetConfig.APP_HOST)
            .addPathHandler(FormAssetConfig.ASSETS_PREFIX, WebViewAssetLoader.AssetsPathHandler(this))
            .build()

        applyEdgeToEdgeAndImeInsets()
        configureWebView()
        setupBackNavigation()

        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState)
        } else {
            webView.loadUrl(FormAssetConfig.INDEX_URL)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        webView.saveState(outState)
    }

    override fun onDestroy() {
        filePathCallback?.onReceiveValue(null)
        filePathCallback = null
        ioExecutor.shutdown()
        webView.removeJavascriptInterface("FormStore")
        webView.removeJavascriptInterface("FormDownloadBridge")
        webView.destroy()
        super.onDestroy()
    }

    private fun applyEdgeToEdgeAndImeInsets() {
        ViewCompat.setOnApplyWindowInsetsListener(rootContainer) { view, windowInsets ->
            val barsAndCutout = windowInsets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            val ime = windowInsets.getInsets(WindowInsetsCompat.Type.ime())
            val bottomInset = maxOf(barsAndCutout.bottom, ime.bottom)

            view.setPadding(barsAndCutout.left, 0, barsAndCutout.right, 0)

            topInsetSpacer.layoutParams = topInsetSpacer.layoutParams.apply {
                height = barsAndCutout.top
            }
            bottomInsetSpacer.layoutParams = bottomInsetSpacer.layoutParams.apply {
                height = bottomInset
            }

            windowInsets
        }
        ViewCompat.requestApplyInsets(rootContainer)
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        webView.setBackgroundColor(getColor(R.color.buddy_bg))
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            cacheMode = WebSettings.LOAD_NO_CACHE
            allowFileAccess = false
            allowContentAccess = true
            builtInZoomControls = false
            displayZoomControls = false
            setSupportZoom(false)
            useWideViewPort = true
            loadWithOverviewMode = true
            mediaPlaybackRequiresUserGesture = false
        }

        webView.addJavascriptInterface(FormStoreJsBridge(), "FormStore")
        webView.addJavascriptInterface(FormDownloadJsBridge(), "FormDownloadBridge")

        webView.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(
                view: WebView,
                request: WebResourceRequest
            ): WebResourceResponse? {
                return assetLoader.shouldInterceptRequest(request.url)
            }

            override fun shouldOverrideUrlLoading(
                view: WebView,
                request: WebResourceRequest
            ): Boolean {
                return !FormAssetConfig.isAppAssetUrl(request.url?.toString())
            }

            override fun onPageFinished(view: WebView, url: String?) {
                super.onPageFinished(view, url)
                injectBlobDownloadBridge(view)
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                callback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?
            ): Boolean {
                filePathCallback?.onReceiveValue(null)
                filePathCallback = callback

                val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "*/*"
                    putExtra(
                        Intent.EXTRA_MIME_TYPES,
                        arrayOf("application/json", "text/plain", "application/octet-stream", "*/*")
                    )
                }

                return try {
                    fileChooserLauncher.launch(intent)
                    true
                } catch (_: ActivityNotFoundException) {
                    filePathCallback?.onReceiveValue(null)
                    filePathCallback = null
                    Toast.makeText(this@MainActivity, R.string.file_picker_unavailable, Toast.LENGTH_LONG).show()
                    false
                }
            }
        }

        webView.setDownloadListener { url, _, contentDisposition, mimeType, _ ->
            handleWebViewDownload(url, contentDisposition, mimeType)
        }
    }

    private fun setupBackNavigation() {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (webView.canGoBack()) {
                    webView.goBack()
                } else {
                    isEnabled = false
                    onBackPressedDispatcher.onBackPressed()
                }
            }
        })
    }

    private fun injectBlobDownloadBridge(view: WebView) {
        val js = """
            (function() {
                if (window.__formDlHooked) return;
                window.__formDlHooked = true;
                var origClick = HTMLAnchorElement.prototype.click;
                HTMLAnchorElement.prototype.click = function() {
                    try {
                        var href = this.getAttribute('href') || this.href || '';
                        var dl = this.getAttribute('download') || '';
                        if (window.FormDownloadBridge && href.indexOf('blob:') === 0) {
                            var fname = dl || 'form-export.json';
                            fetch(href).then(function(r) { return r.blob(); }).then(function(blob) {
                                var reader = new FileReader();
                                reader.onloadend = function() {
                                    window.FormDownloadBridge.saveBase64(
                                        String(reader.result || ''),
                                        fname,
                                        blob.type || 'application/octet-stream'
                                    );
                                };
                                reader.readAsDataURL(blob);
                            }).catch(function() {});
                            return;
                        }
                        if (window.FormDownloadBridge && href.indexOf('data:') === 0) {
                            window.FormDownloadBridge.saveBase64(href, dl || 'form-export.json', '');
                            return;
                        }
                    } catch (e) {}
                    return origClick.apply(this, arguments);
                };
            })();
        """.trimIndent()
        view.evaluateJavascript(js, null)
    }

    private fun handleWebViewDownload(
        url: String?,
        contentDisposition: String?,
        mimeType: String?
    ) {
        val targetUrl = url?.trim().orEmpty()
        if (targetUrl.isEmpty()) return

        if (DownloadHelper.isDataUrl(targetUrl)) {
            val parsed = DownloadHelper.parseDataUrl(targetUrl)
            val bytes = parsed?.let { DownloadHelper.decodeDataUrlBytes(it) }
            if (parsed == null || bytes == null) {
                Toast.makeText(this, R.string.download_failed, Toast.LENGTH_SHORT).show()
                return
            }
            val inferredName = DownloadHelper.inferFilenameFromHeaders(
                url = targetUrl,
                contentDisposition = contentDisposition,
                mimeType = mimeType ?: parsed.mimeType
            )
            saveBytesAsync(bytes, inferredName, mimeType ?: parsed.mimeType)
        }
    }

    private fun saveBytesAsync(bytes: ByteArray, rawFilename: String?, mimeType: String?) {
        ioExecutor.execute {
            val savedName = DownloadHelper.saveBytesToDownloads(
                context = applicationContext,
                bytes = bytes,
                rawFileName = rawFilename,
                providedMimeType = mimeType
            )
            runOnUiThread {
                if (savedName != null) {
                    Toast.makeText(
                        this,
                        getString(R.string.download_saved_fmt, savedName),
                        Toast.LENGTH_LONG
                    ).show()
                } else {
                    Toast.makeText(this, R.string.download_failed, Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private inner class FormStoreJsBridge {
        @JavascriptInterface
        fun readState(): String = formStore.readState()

        @JavascriptInterface
        fun writeState(json: String): Boolean = formStore.writeState(json)
    }

    private inner class FormDownloadJsBridge {
        @JavascriptInterface
        fun saveBase64(dataUrlOrBase64: String, filename: String?, mimeType: String?) {
            val bytes = DownloadHelper.decodeBase64Payload(dataUrlOrBase64)
            if (bytes == null) {
                runOnUiThread {
                    Toast.makeText(this@MainActivity, R.string.download_failed, Toast.LENGTH_SHORT).show()
                }
                return
            }
            val resolvedMime = mimeType?.takeIf { it.isNotBlank() }
                ?: DownloadHelper.parseDataUrl(dataUrlOrBase64)?.mimeType
            saveBytesAsync(bytes, filename, resolvedMime)
        }
    }
}
