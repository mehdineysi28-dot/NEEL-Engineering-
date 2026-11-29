package com.neel.accessbrowser

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/** App-private on-device storage; profiles are never uploaded by this app. */
class ProfileStore(context:Context) {
 private val prefs=context.getSharedPreferences("neel_profiles_private",Context.MODE_PRIVATE)
 fun all():List<ImportedProfile> {
  val a=JSONArray(prefs.getString("profiles","[]"))
  return (0 until a.length()).map { val p=a.getJSONObject(it);ImportedProfile(p.getString("name"),p.getString("type"),p.getString("config")) }
 }
 fun add(profile:ImportedProfile) {
  val list=all().filterNot{it.name==profile.name}.toMutableList();list.add(profile)
  val a=JSONArray();list.forEach{a.put(JSONObject().put("name",it.name).put("type",it.type).put("config",it.configJson))}
  check(prefs.edit().putString("profiles",a.toString()).commit())
 }
 fun remove(name:String) {
  val a=JSONArray();all().filterNot{it.name==name}.forEach{a.put(JSONObject().put("name",it.name).put("type",it.type).put("config",it.configJson))}
  check(prefs.edit().putString("profiles",a.toString()).commit())
 }
}
