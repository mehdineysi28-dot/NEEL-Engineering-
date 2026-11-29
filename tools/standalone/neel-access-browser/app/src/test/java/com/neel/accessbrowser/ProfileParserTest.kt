package com.neel.accessbrowser

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Base64

class ProfileParserTest {
 @Test fun vless(){val p=ProfileParser.parse("vless://00000000-0000-0000-0000-000000000001@example.com:443?security=tls&sni=example.com#Test");assertEquals("VLESS",p.type);assertEquals("Test",p.name);assertEquals("vless",JSONObject(p.configJson).getJSONArray("outbounds").getJSONObject(0).getString("type"))}
 @Test fun trojan(){assertEquals("Trojan",ProfileParser.parse("trojan://secret@example.com:443?sni=example.com#T").type)}
 @Test fun vmess(){val j="""{"add":"example.com","port":"443","id":"00000000-0000-0000-0000-000000000001","ps":"VM"}""";val b=Base64.getEncoder().encodeToString(j.toByteArray());assertEquals("VMess",ProfileParser.parse("vmess://$b").type)}
 @Test fun singBoxJson(){assertEquals("sing-box JSON",ProfileParser.parse("""{"outbounds":[{"type":"direct","tag":"direct"}]}""").type)}
}
