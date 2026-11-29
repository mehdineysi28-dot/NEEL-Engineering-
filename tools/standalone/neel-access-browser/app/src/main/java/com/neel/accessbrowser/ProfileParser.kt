package com.neel.accessbrowser

import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.net.URLDecoder
import java.nio.charset.StandardCharsets
import java.util.Base64

data class ImportedProfile(val name: String, val type: String, val configJson: String)

object ProfileParser {
 fun parse(input: String): ImportedProfile {
  val raw=input.trim()
  require(raw.isNotEmpty()) { "متن پروفایل خالی است" }
  if(raw.startsWith("{")) {
   val root=JSONObject(raw)
   require(root.optJSONArray("outbounds")?.length()?.let { it>0 }==true) { "فایل JSON فاقد outbound است" }
   return ImportedProfile("پروفایل sing-box","sing-box JSON",root.toString(2))
  }
  return when {
   raw.startsWith("vless://",true)->vless(raw)
   raw.startsWith("trojan://",true)->trojan(raw)
   raw.startsWith("vmess://",true)->vmess(raw)
   raw.startsWith("ss://",true)->shadowsocks(raw)
   else->throw IllegalArgumentException("قالب پروفایل پشتیبانی نمی‌شود")
  }
 }
 private fun vless(raw:String):ImportedProfile {
  val u=URI(raw); val host=u.host?:error("آدرس سرور پیدا نشد")
  val port=u.port.takeIf{it>0}?:error("پورت نامعتبر است")
  val q=query(u.rawQuery)
  val out=JSONObject().put("type","vless").put("tag","proxy").put("server",host).put("server_port",port)
   .put("uuid",u.userInfo?.substringBefore(':')?:error("شناسه VLESS پیدا نشد"))
  q["flow"]?.takeIf{it.isNotBlank()}?.let{out.put("flow",it)}
  tls(out,q); transport(out,q)
  return make(name(u.rawFragment,"VLESS $host"),"VLESS",out)
 }
 private fun trojan(raw:String):ImportedProfile {
  val u=URI(raw); val host=u.host?:error("آدرس سرور پیدا نشد")
  val port=u.port.takeIf{it>0}?:error("پورت نامعتبر است"); val q=query(u.rawQuery)
  val out=JSONObject().put("type","trojan").put("tag","proxy").put("server",host).put("server_port",port)
   .put("password",u.userInfo?.substringBefore(':')?:error("رمز Trojan پیدا نشد"))
  tls(out,q); transport(out,q)
  return make(name(u.rawFragment,"Trojan $host"),"Trojan",out)
 }
 private fun vmess(raw:String):ImportedProfile {
  val data=JSONObject(b64(raw.removePrefix("vmess://").substringBefore('#').substringBefore('?')))
  val host=data.optString("add"); val port=data.optString("port").toIntOrNull()?:error("پورت VMess نامعتبر است")
  require(host.isNotBlank()&&data.optString("id").isNotBlank()){"اطلاعات VMess ناقص است"}
  val out=JSONObject().put("type","vmess").put("tag","proxy").put("server",host).put("server_port",port)
   .put("uuid",data.getString("id")).put("security",data.optString("scy","auto"))
  if(data.optString("tls")=="tls") out.put("tls",JSONObject().put("enabled",true).put("server_name",data.optString("sni").ifBlank{host}))
  when(data.optString("net")) {
   "", "tcp" -> Unit
   "ws" -> { val h=JSONObject(); data.optString("host").takeIf{it.isNotBlank()}?.let{h.put("Host",it)}
    out.put("transport",JSONObject().put("type","ws").put("path",data.optString("path")).put("headers",h)) }
   else -> error("انتقال VMess پشتیبانی نشده است")
  }
  return make(data.optString("ps").ifBlank{"VMess $host"},"VMess",out)
 }
 private fun shadowsocks(raw:String):ImportedProfile {
  val body=raw.removePrefix("ss://").substringBefore('#').substringBefore('?')
  val decoded=if(body.contains('@')) body else b64(body)
  val at=decoded.lastIndexOf('@'); require(at>0){"قالب Shadowsocks نامعتبر است"}
  val auth=decoded.substring(0,at); val server=decoded.substring(at+1)
  val credentials=if(auth.contains(':')) auth else b64(auth)
  val method=credentials.substringBefore(':'); val password=credentials.substringAfter(':',"")
  val host=server.substringBeforeLast(':'); val port=server.substringAfterLast(':').toIntOrNull()?:error("پورت نامعتبر است")
  require(method.isNotBlank()&&password.isNotBlank()&&host.isNotBlank()){"اطلاعات Shadowsocks ناقص است"}
  val out=JSONObject().put("type","shadowsocks").put("tag","proxy").put("server",host).put("server_port",port).put("method",method).put("password",password)
  return make(name(raw.substringAfter('#',""),"Shadowsocks $host"),"Shadowsocks",out)
 }
 private fun tls(out:JSONObject,q:Map<String,String>) {
  if(q["security"]=="tls"||q["security"]=="reality"||q["sni"]!=null||q["pbk"]!=null) {
   val t=JSONObject().put("enabled",true); q["sni"]?.let{t.put("server_name",it)}
   if(q["security"]=="reality"||q["pbk"]!=null) t.put("reality",JSONObject().put("enabled",true).put("public_key",q["pbk"].orEmpty()).put("short_id",q["sid"].orEmpty()))
   q["fp"]?.let{t.put("utls",JSONObject().put("enabled",true).put("fingerprint",it))}
   out.put("tls",t)
  }
 }
 private fun transport(out:JSONObject,q:Map<String,String>) {
  when(q["type"]) {
   "ws"->{val t=JSONObject().put("type","ws");q["path"]?.let{t.put("path",it)};q["host"]?.let{t.put("headers",JSONObject().put("Host",it))};out.put("transport",t)}
   "grpc"->{val t=JSONObject().put("type","grpc");q["serviceName"]?.let{t.put("service_name",it)};out.put("transport",t)}
   null,"","tcp"->Unit
   else->throw IllegalArgumentException("نوع انتقال پروفایل پشتیبانی نشده است")
  }
 }
 private fun make(name:String,type:String,out:JSONObject):ImportedProfile {
  val outs=JSONArray().put(out).put(JSONObject().put("type","direct").put("tag","direct")).put(JSONObject().put("type","block").put("tag","block"))
  val cfg=JSONObject().put("log",JSONObject().put("level","warn")).put("outbounds",outs).put("route",JSONObject().put("final","proxy"))
  return ImportedProfile(name,type,cfg.toString(2))
 }
 private fun query(s:String?):Map<String,String> = s.orEmpty().split("&").mapNotNull{val p=it.split("=",limit=2);if(p.size==2) dec(p[0]) to dec(p[1]) else null}.toMap()
 private fun name(s:String?,fallback:String)=s?.takeIf{it.isNotBlank()}?.let(::dec)?:fallback
 private fun dec(s:String)=URLDecoder.decode(s.replace("+","%2B"),StandardCharsets.UTF_8.name())
 private fun b64(s:String):String { val n=s.replace('-','+').replace('_','/');val p=n+"=".repeat((4-n.length%4)%4);val bytes=try{Base64.getDecoder().decode(p)}catch(_:Exception){Base64.getUrlDecoder().decode(p)};return String(bytes,StandardCharsets.UTF_8) }
}
