package com.neel.accessbrowser
import android.annotation.SuppressLint
import android.net.Uri
import android.os.Bundle
import android.webkit.*
import androidx.activity.ComponentActivity
import androidx.activity.compose.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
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
 override fun onCreate(savedInstanceState:Bundle?) {
  super.onCreate(savedInstanceState)
  val store=ProfileStore(this)
  setContent {
   CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
    MaterialTheme {
     var address by remember { mutableStateOf("https://www.google.com") }
     var currentUrl by remember { mutableStateOf(address) }
     var webView by remember { mutableStateOf<WebView?>(null) }
     var title by remember { mutableStateOf("مرورگر نیل") }
     var profiles by remember { mutableStateOf(store.all()) }
     var showProfiles by remember { mutableStateOf(false) }
     var showImport by remember { mutableStateOf(false) }
     var importText by remember { mutableStateOf("") }
     var message by remember { mutableStateOf<String?>(null) }
     val openFile=rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri:Uri? ->
      if(uri!=null) try {
       val text=contentResolver.openInputStream(uri)?.bufferedReader()?.use{it.readText()}?:error("فایل خوانده نشد")
       val p=ProfileParser.parse(text);store.add(p);profiles=store.all();message="پروفایل «"+p.name+"» ذخیره شد"
      } catch(e:Exception) { message=e.message?: "خطا در خواندن پروفایل" }
     }
     fun navigate(raw:String) {
      val input=raw.trim();if(input.isEmpty())return
      val target=when {
       input.startsWith("https://",true)||input.startsWith("http://",true)->input
       input.contains(" ")||!input.contains(".")->"https://www.google.com/search?q="+URLEncoder.encode(input,StandardCharsets.UTF_8.name())
       else->"https://"+input
      }
      address=target;currentUrl=target;webView?.loadUrl(target)
     }
     BackHandler(enabled=webView?.canGoBack()==true){webView?.goBack()}
     Scaffold { padding ->
      Column(Modifier.fillMaxSize().padding(padding)) {
       Row(Modifier.fillMaxWidth().padding(8.dp),verticalAlignment=Alignment.CenterVertically) {
        OutlinedTextField(address,{address=it},Modifier.weight(1f),singleLine=true,label={Text("نشانی یا جست‌وجو")},keyboardOptions=KeyboardOptions(imeAction=ImeAction.Go),keyboardActions=KeyboardActions(onGo={navigate(address)}))
        Spacer(Modifier.width(6.dp));Button(onClick={navigate(address)}){Text("برو")}
       }
       Row(Modifier.fillMaxWidth().padding(horizontal=8.dp),horizontalArrangement=Arrangement.spacedBy(6.dp)) {
        OutlinedButton(onClick={webView?.goBack()},enabled=webView?.canGoBack()==true){Text("قبلی")}
        OutlinedButton(onClick={webView?.goForward()},enabled=webView?.canGoForward()==true){Text("بعدی")}
        OutlinedButton(onClick={webView?.reload()}){Text("تازه‌سازی")}
        Spacer(Modifier.weight(1f));Button(onClick={showProfiles=true}){Text("پروفایل‌ها")}
       }
       Text(title,Modifier.padding(horizontal=12.dp,vertical=4.dp),style=MaterialTheme.typography.labelMedium,maxLines=1)
       AndroidView(Modifier.weight(1f).fillMaxWidth(),factory={ctx->
        WebView(ctx).apply {
         settings.javaScriptEnabled=true;settings.domStorageEnabled=true
         settings.allowFileAccess=false;settings.allowContentAccess=false
         settings.javaScriptCanOpenWindowsAutomatically=false;settings.setSupportMultipleWindows(false)
         settings.mixedContentMode=WebSettings.MIXED_CONTENT_NEVER_ALLOW
         settings.safeBrowsingEnabled=true
         webChromeClient=WebChromeClient()
         webViewClient=object:WebViewClient(){
          override fun shouldOverrideUrlLoading(view:WebView,request:WebResourceRequest):Boolean {
           val scheme=request.url.scheme?.lowercase();return scheme!="https"&&scheme!="http"
          }
          override fun onPageFinished(view:WebView,url:String){address=url;title=view.title?:url}
         }
         webView=this;loadUrl(currentUrl)
        }
       },update={webView=it})
       Text("اتصال VPN در این نسخه هنوز فعال نشده است",Modifier.fillMaxWidth().padding(8.dp),style=MaterialTheme.typography.labelSmall,color=MaterialTheme.colorScheme.error)
      }
     }
     if(showProfiles) AlertDialog(onDismissRequest={showProfiles=false},title={Text("پروفایل‌های ذخیره‌شده")},text={
      Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
       Text("پروفایل‌ها فقط روی همین دستگاه ذخیره می‌شوند.")
       if(profiles.isEmpty()) Text("هنوز پروفایلی وارد نشده است")
       LazyColumn(Modifier.heightIn(max=260.dp)) {
        items(profiles,key={it.name}) { p ->
         Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
          Column(Modifier.weight(1f)){Text(p.name);Text(p.type,style=MaterialTheme.typography.labelSmall)}
          TextButton(onClick={store.remove(p.name);profiles=store.all()}){Text("حذف")}
         }
        }
       }
       OutlinedButton(onClick={showImport=true;showProfiles=false},Modifier.fillMaxWidth()){Text("واردکردن متن یا لینک")}
       OutlinedButton(onClick={openFile.launch(arrayOf("application/json","text/plain","*/*"))},Modifier.fillMaxWidth()){Text("انتخاب فایل JSON")}
      }
     },confirmButton={TextButton(onClick={showProfiles=false}){Text("بستن")}})
     if(showImport) AlertDialog(onDismissRequest={showImport=false},title={Text("افزودن پروفایل")},text={
      Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
       Text("لینک VLESS، VMess، Trojan، Shadowsocks یا JSON سینگ‌باکس را وارد کن.")
       OutlinedTextField(importText,{importText=it},Modifier.fillMaxWidth().heightIn(min=130.dp),placeholder={Text("لینک یا محتوای JSON")},minLines=4)
      }
     },confirmButton={TextButton(onClick={
      try { val p=ProfileParser.parse(importText);store.add(p);profiles=store.all();message="پروفایل «"+p.name+"» ذخیره شد";importText="";showImport=false }
      catch(e:Exception){message=e.message?: "پروفایل قابل خواندن نیست"}
     }){Text("ذخیره")}},dismissButton={TextButton(onClick={showImport=false}){Text("انصراف")}})
     message?.let { msg -> AlertDialog(onDismissRequest={message=null},title={Text("پیام")},text={Text(msg)},confirmButton={TextButton(onClick={message=null}){Text("باشه")}}) }
    }
   }
  }
 }
}