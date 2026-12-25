package tj.dushanbedrive.game;

import android.util.Base64;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.Signature;
import java.security.spec.X509EncodedKeySpec;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONObject;

/** Список файлов игры одного выпуска. Подписан: без верной подписи не читается вовсе. */
final class Manifest {
    static final class Item { String path, sha, base; long size; }
    static final class Pack { String id, name; boolean need; final List<Item> files = new ArrayList<>(); long size() { long n = 0; for (Item i : files) n += i.size; return n; } }

    final byte[] raw; final String sig, name, server, next, store; final int v, minApp;
    final List<Pack> packs = new ArrayList<>(); final Map<String, Item> byPath = new HashMap<>(); private final Map<String, String> bases = new HashMap<>();

    Manifest(byte[] raw, String sig) throws Exception {
        Signature s = Signature.getInstance("SHA256withECDSA");
        s.initVerify(KeyFactory.getInstance("EC").generatePublic(new X509EncodedKeySpec(Base64.decode(BuildConfig.KEY, Base64.DEFAULT))));
        s.update(raw); if (!s.verify(Base64.decode(sig.trim(), Base64.DEFAULT))) throw new SecurityException("подпись списка файлов не сходится");
        this.raw = raw; this.sig = sig.trim(); JSONObject o = new JSONObject(new String(raw, StandardCharsets.UTF_8));
        if (!"dushanbe-drive".equals(o.getString("game"))) throw new SecurityException("список не от этой игры");
        v = o.getInt("v"); name = o.optString("name"); minApp = o.optInt("minApp", 1); server = o.optString("server"); next = o.optString("next"); store = o.optString("store");
        JSONObject b = o.getJSONObject("bases"); for (java.util.Iterator<String> i = b.keys(); i.hasNext(); ) { String k = i.next(); bases.put(k, b.getString(k)); }
        JSONArray ps = o.getJSONArray("packs");
        for (int i = 0; i < ps.length(); i++) {
            JSONObject p = ps.getJSONObject(i); Pack k = new Pack(); k.id = p.getString("id"); k.name = p.getString("name"); k.need = p.getBoolean("need"); JSONArray fs = p.getJSONArray("files");
            for (int j = 0; j < fs.length(); j++) {
                JSONArray f = fs.getJSONArray(j); Item it = new Item(); it.path = f.getString(0); it.size = f.getLong(1); it.sha = f.getString(2); it.base = f.getString(3);
                if (!it.sha.matches("[0-9a-f]{64}") || it.path.contains("..") || !bases.containsKey(it.base)) throw new SecurityException("неверная запись в списке");
                k.files.add(it); byPath.put(it.path, it);
            }
            packs.add(k);
        }
    }

    /** Адрес файла: либо по его отпечатку, либо по обычному пути. */
    URL url(Item i, URL from) throws Exception { String b = bases.get(i.base); return "f".equals(i.base) ? new URL(new URL(from, b), i.sha) : new URL(new URL(from, b), i.path.replace(" ", "%20")); }
    Pack pack(String id) { for (Pack p : packs) if (p.id.equals(id)) return p; return null; }
}
