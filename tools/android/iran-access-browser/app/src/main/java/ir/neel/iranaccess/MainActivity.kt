package ir.neel.iranaccess

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.webkit.ProxyConfig
import androidx.webkit.ProxyController
import androidx.webkit.WebViewFeature
import java.util.concurrent.Executor

class MainActivity : Activity() {
    private val bg = Color.rgb(16, 19, 25)
    private val panel = Color.rgb(27, 32, 41)
    private val accent = Color.rgb(255, 91, 65)
    private val foreground = Color.rgb(240, 243, 248)
    private val muted = Color.rgb(157, 167, 181)
    private lateinit var web: WebView
    private lateinit var address: EditText
    private lateinit var status: TextView
    private var proxyEnabled = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        buildInterface()
        configureWebView()
        if (savedInstanceState == null) showHome()
        else web.restoreState(savedInstanceState)
    }

    private fun buildInterface() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(bg)
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(12, 12, 12, 8)
        }
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val brand = TextView(this).apply {
            text = "دسترسی  •  NEEL"
            textSize = 19f
            setTextColor(foreground)
            typeface = Typeface.DEFAULT_BOLD
        }
        header.addView(brand, LinearLayout.LayoutParams(0, -2, 1f))
        val privacy = Button(this).apply {
            text = "اتصال امن"
            isAllCaps = false
            setTextColor(foreground)
            setBackgroundColor(panel)
            setOnClickListener { showProxyOptions() }
        }
        header.addView(privacy)
        root.addView(header)

        address = EditText(this).apply {
            hint = "نشانی سایت یا عبارت جست‌وجو"
            textSize = 15f
            singleLine = true
            setTextColor(foreground)
            setHintTextColor(muted)
            setBackgroundColor(panel)
            setPadding(16, 4, 16, 4)
            layoutDirection = View.LAYOUT_DIRECTION_LTR
            textDirection = View.TEXT_DIRECTION_LTR
            imeOptions = EditorInfo.IME_ACTION_GO
            setOnEditorActionListener { _, action, _ ->
                if (action == EditorInfo.IME_ACTION_GO || action == EditorInfo.IME_ACTION_DONE) {
                    navigate(address.text.toString()); true
                } else false
            }
        }
        val addressParams = LinearLayout.LayoutParams(-1, 52).apply { topMargin = 12 }
        root.addView(address, addressParams)

        status = TextView(this).apply {
            text = "اتصال عادی"
            textSize = 12f
            setTextColor(muted)
            setPadding(4, 7, 4, 7)
        }
        root.addView(status)

        web = WebView(this).apply {
            setBackgroundColor(bg)
            layoutDirection = View.LAYOUT_DIRECTION_LTR
        }
        root.addView(web, LinearLayout.LayoutParams(-1, 0, 1f))

        val controls = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            setPadding(0, 8, 0, 0)
        }
        addControl(controls, "→") { if (web.canGoForward()) web.goForward() }
        addControl(controls, "⟳") { web.reload() }
        addControl(controls, "خانه") { showHome() }
        addControl(controls, "←") { if (web.canGoBack()) web.goBack() }
        root.addView(controls)
        setContentView(root)
    }

    private fun addControl(parent: LinearLayout, label: String, action: () -> Unit) {
        val button = Button(this).apply {
            text = label
            isAllCaps = false
            textSize = 14f
            setTextColor(foreground)
            setBackgroundColor(panel)
            setOnClickListener { action() }
        }
        val params = LinearLayout.LayoutParams(0, 48, 1f).apply {
            marginStart = 3
            marginEnd = 3
        }
        parent.addView(button, params)
    }

    private fun configureWebView() {
        web.settings.apply {
            javaScriptEnabled = false
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            setSupportMultipleWindows(false)
            javaScriptCanOpenWindowsAutomatically = false
            builtInZoomControls = true
            displayZoomControls = false
            safeBrowsingEnabled = true
            mixedContentMode = android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW
        }
        web.webChromeClient = WebChromeClient()
        web.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                url?.let { if (it.startsWith("http")) address.setText(it) }
                status.text = if (proxyEnabled) "پراکسی محلی فعال شده؛ وضعیت اتصال Tor باید در Orbot بررسی شود" else "اتصال عادی"
            }
            override fun onReceivedSslError(view: WebView?, handler: SslErrorHandler?, error: android.net.http.SslError?) {
                handler?.cancel()
                Toast.makeText(this@MainActivity, "گواهی امنیتی سایت معتبر نیست؛ اتصال لغو شد.", Toast.LENGTH_LONG).show()
            }
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val uri = request?.url ?: return true
                return if (uri.scheme == "http" || uri.scheme == "https") false else true
            }
        }
    }

    private fun navigate(raw: String) {
        val value = raw.trim()
        if (value.isEmpty()) return
        val target = when {
            value.startsWith("https://") || value.startsWith("http://") -> value
            value.contains(".") && !value.contains(" ") -> "https://$value"
            else -> "https://html.duckduckgo.com/html/?q=" + Uri.encode(value)
        }
        web.loadUrl(target)
    }

    private fun showHome() {
        address.setText("")
        val html = """
            <!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <body style="margin:0;background:#101319;color:#f0f3f8;font-family:sans-serif">
            <main style="max-width:680px;margin:12vh auto;padding:24px;text-align:center">
            <div style="font-size:42px;font-weight:800;color:#ff5b41">دسترسی</div>
            <p style="color:#9da7b5">مرورگر اختصاصی فارسی</p>
            <p style="line-height:2">نشانی سایت را در نوار بالا وارد کن یا عبارت موردنظرت را جست‌وجو کن.</p>
            <div style="margin-top:32px;padding:16px;background:#1b2029;border-radius:16px">
            <b>حریم خصوصی</b><p style="color:#9da7b5">اتصال امن از طریق Orbot اختیاری است. وضعیت واقعی اتصال را در خود Orbot بررسی کن.</p>
            </div></main></body></html>
        """.trimIndent()
        web.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null)
    }

    private fun showProxyOptions() {
        val choices = arrayOf("فعال‌سازی پراکسی Orbot", "باز کردن Orbot", "قطع پراکسی و اتصال عادی")
        android.app.AlertDialog.Builder(this)
            .setTitle("اتصال امن")
            .setItems(choices) { _, which ->
                when (which) {
                    0 -> enableOrbotProxy()
                    1 -> openOrbot()
                    2 -> disableProxy()
                }
            }
            .setNegativeButton("بستن", null)
            .show()
    }

    private fun openOrbot() {
        val launch = packageManager.getLaunchIntentForPackage("org.torproject.android")
        if (launch != null) startActivity(launch)
        else {
            Toast.makeText(this, "Orbot نصب نیست؛ ابتدا آن را از منبع رسمی نصب کن.", Toast.LENGTH_LONG).show()
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://orbot.app/")))
        }
    }

    private fun enableOrbotProxy() {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)) {
            Toast.makeText(this, "نسخه WebView دستگاه از پراکسی برنامه‌ای پشتیبانی نمی‌کند.", Toast.LENGTH_LONG).show()
            return
        }
        val config = ProxyConfig.Builder()
            .addProxyRule("http://127.0.0.1:8118")
            .addBypassRule("localhost")
            .addBypassRule("127.0.0.1")
            .build()
        ProxyController.getInstance().setProxyOverride(config, Executor { it.run() }) {
            proxyEnabled = true
            status.text = "پراکسی تنظیم شد؛ اتصال Tor هنوز تأیید نشده است"
            Toast.makeText(this, "پراکسی تنظیم شد. Orbot را باز کن و اتصال آن را برقرار کن.", Toast.LENGTH_LONG).show()
            openOrbot()
        }
    }

    private fun disableProxy() {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)) return
        ProxyController.getInstance().clearProxyOverride(Executor { it.run() }) {
            proxyEnabled = false
            status.text = "اتصال عادی"
            Toast.makeText(this, "پراکسی مرورگر قطع شد.", Toast.LENGTH_SHORT).show()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        web.saveState(outState)
        super.onSaveInstanceState(outState)
    }

    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else super.onBackPressed()
    }

    override fun onDestroy() {
        web.destroy()
        super.onDestroy()
    }
}
