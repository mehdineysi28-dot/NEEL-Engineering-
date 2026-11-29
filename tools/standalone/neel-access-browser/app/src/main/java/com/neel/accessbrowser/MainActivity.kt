package com.neel.accessbrowser

import android.annotation.SuppressLint
import android.os.Bundle
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import java.net.URLEncoder
import java.nio.charset.StandardCharsets

class MainActivity : ComponentActivity() {
    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
                MaterialTheme {
                    var address by remember { mutableStateOf("https://www.google.com") }
                    var currentUrl by remember { mutableStateOf(address) }
                    var webView by remember { mutableStateOf<WebView?>(null) }
                    var pageTitle by remember { mutableStateOf("مرورگر نیل") }

                    fun navigate(raw: String) {
                        val input = raw.trim()
                        if (input.isEmpty()) return
                        val target = when {
                            input.startsWith("https://", true) || input.startsWith("http://", true) -> input
                            input.contains(" ") || !input.contains(".") ->
                                "https://www.google.com/search?q=" + URLEncoder.encode(input, StandardCharsets.UTF_8.name())
                            else -> "https://$input"
                        }
                        if (!target.startsWith("https://") && !target.startsWith("http://")) return
                        address = target
                        currentUrl = target
                        webView?.loadUrl(target)
                    }

                    BackHandler(enabled = webView?.canGoBack() == true) { webView?.goBack() }

                    Scaffold { padding ->
                        Column(Modifier.fillMaxSize().padding(padding)) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(10.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                OutlinedTextField(
                                    value = address,
                                    onValueChange = { address = it },
                                    modifier = Modifier.weight(1f),
                                    singleLine = true,
                                    label = { Text("نشانی یا عبارت جست‌وجو") },
                                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go),
                                    keyboardActions = KeyboardActions(onGo = { navigate(address) })
                                )
                                Spacer(Modifier.width(8.dp))
                                Button(onClick = { navigate(address) }) { Text("برو") }
                            }
                            Row(Modifier.fillMaxWidth().padding(horizontal = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                OutlinedButton(onClick = { webView?.goBack() }, enabled = webView?.canGoBack() == true) { Text("قبلی") }
                                OutlinedButton(onClick = { webView?.goForward() }, enabled = webView?.canGoForward() == true) { Text("بعدی") }
                                OutlinedButton(onClick = { webView?.reload() }) { Text("بارگذاری مجدد") }
                            }
                            Text(pageTitle, modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp), style = MaterialTheme.typography.labelMedium)
                            AndroidView(
                                modifier = Modifier.fillMaxSize(),
                                factory = { context ->
                                    WebView(context).apply {
                                        settings.javaScriptEnabled = false
                                        settings.domStorageEnabled = false
                                        settings.allowFileAccess = false
                                        settings.allowContentAccess = false
                                        settings.setSupportMultipleWindows(false)
                                        webViewClient = object : WebViewClient() {
                                            override fun onPageFinished(view: WebView, url: String) {
                                                currentUrl = url
                                                address = url
                                                pageTitle = view.title ?: url
                                            }
                                            override fun shouldOverrideUrlLoading(view: WebView, url: String): Boolean {
                                                return !(url.startsWith("https://") || url.startsWith("http://"))
                                            }
                                        }
                                        webView = this
                                        loadUrl(currentUrl)
                                    }
                                },
                                update = { webView = it }
                            )
                        }
                    }
                }
            }
        }
    }
}
