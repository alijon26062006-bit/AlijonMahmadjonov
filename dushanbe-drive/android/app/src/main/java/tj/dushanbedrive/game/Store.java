package tj.dushanbedrive.game;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.StatFs;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Файлы игры на телефоне. Каждый лежит под именем своего SHA-256, поэтому обновление докачивает только изменившееся,
 * а прошлый выпуск остаётся целым, пока новый не запустился. Что лежит внутри APK, второй раз не скачивается.
 */
final class Store {
    private static final String IN = "core/";
    private final Context app; final File dir, files; private final SharedPreferences mem; private final Map<String, String> inApk = new HashMap<>();
    final Manifest built; volatile Manifest cur; private Manifest prev;

    Store(Context c) {
        app = c; dir = new File(c.getFilesDir(), "game"); files = new File(dir, "f"); files.mkdirs(); mem = c.getSharedPreferences("store", Context.MODE_PRIVATE);
        try { built = new Manifest(read(c.getAssets().open(IN + "manifest.json")), new String(read(c.getAssets().open(IN + "manifest.sig")), StandardCharsets.UTF_8)); } catch (Exception e) { throw new IllegalStateException("APK собран без списка файлов", e); }
        for (Manifest.Item i : built.pack("core").files) inApk.put(i.sha, i.path);
        cur = load("cur"); prev = load("prev"); if (cur == null || cur.v < built.v) { prev = cur; cur = built; } // приложение обновилось через магазин: внутри него выпуск новее
    }

    static byte[] read(InputStream s) throws IOException { try (InputStream i = s) { ByteArrayOutputStream o = new ByteArrayOutputStream(); byte[] b = new byte[16384]; int n; while ((n = i.read(b)) > 0) o.write(b, 0, n); return o.toByteArray(); } }
    private Manifest load(String n) { try { return new Manifest(read(new FileInputStream(new File(dir, n + ".json"))), new String(read(new FileInputStream(new File(dir, n + ".sig"))), StandardCharsets.UTF_8)); } catch (Exception e) { return null; } }
    private void put(String n, byte[] b) throws IOException { File t = new File(dir, n + ".new"); try (FileOutputStream o = new FileOutputStream(t)) { o.write(b); o.getFD().sync(); } if (!t.renameTo(new File(dir, n))) throw new IOException("не удалось записать " + n); }
    private void save(String n, Manifest m) throws IOException { put(n + ".sig", m.sig.getBytes(StandardCharsets.UTF_8)); put(n + ".json", m.raw); }

    File file(Manifest.Item i) { return new File(files, i.sha); }
    boolean has(Manifest.Item i) { return inApk.containsKey(i.sha) || file(i).length() == i.size; }
    InputStream open(Manifest.Item i) throws IOException { String a = inApk.get(i.sha); return a != null ? app.getAssets().open(IN + "w/" + a) : new FileInputStream(file(i)); }

    /** Чего не хватает для игры; дополнительные пакеты — только если игрок их уже брал. */
    List<Manifest.Item> missing(Manifest m, String extra) {
        List<Manifest.Item> l = new ArrayList<>(); Set<String> seen = new HashSet<>(), want = wanted();
        for (Manifest.Pack p : m.packs) if (p.need || p.id.equals(extra) || want.contains(p.id)) for (Manifest.Item i : p.files) if (!has(i) && seen.add(i.sha)) l.add(i);
        return l;
    }
    Set<String> wanted() { return new HashSet<>(mem.getStringSet("extra", new HashSet<>())); }
    void want(String id) { Set<String> s = wanted(); s.add(id); mem.edit().putStringSet("extra", s).apply(); }
    boolean hasPack(String id) { Manifest.Pack p = cur.pack(id); if (p == null) return true; for (Manifest.Item i : p.files) if (!has(i)) return false; return true; }

    long free() { return new StatFs(dir.getPath()).getAvailableBytes(); }
    long used() { long n = 0; File[] l = files.listFiles(); if (l != null) for (File f : l) n += f.length(); return n; }

    static String sha(InputStream s) throws Exception { MessageDigest d = MessageDigest.getInstance("SHA-256"); try (InputStream i = s) { byte[] b = new byte[65536]; int n; while ((n = i.read(b)) > 0) d.update(b, 0, n); } StringBuilder o = new StringBuilder(); for (byte x : d.digest()) o.append(Character.forDigit(x >> 4 & 15, 16)).append(Character.forDigit(x & 15, 16)); return o.toString(); }

    interface Step { void at(int n, int all); }
    /** Полная проверка: читаем каждый файл и сверяем отпечаток; испорченные удаляем, их докачает загрузчик. */
    int verify(Step step) {
        List<Manifest.Item> l = new ArrayList<>(); for (Manifest.Pack p : cur.packs) for (Manifest.Item i : p.files) if (!inApk.containsKey(i.sha) && file(i).exists()) l.add(i); int bad = 0, n = 0;
        for (Manifest.Item i : l) { step.at(++n, l.size()); try { if (!i.sha.equals(sha(new FileInputStream(file(i))))) throw new IOException(); } catch (Exception e) { file(i).delete(); bad++; } } return bad;
    }

    /** Новый выпуск полностью скачан — переключаемся на него, прошлый держим на случай отката. */
    synchronized void adopt(Manifest m) throws IOException { if (m.v == cur.v) return; save("prev", cur); prev = cur; save("cur", m); cur = m; }
    boolean isBad(Manifest m) { return mem.getInt("bad", 0) == m.v; }
    /** Игра не запустилась на новом выпуске: возвращаемся к прошлому и новый больше не берём. */
    synchronized boolean rollback() { if (prev == null || prev.v >= cur.v || !missing(prev, null).isEmpty()) return false; mem.edit().putInt("bad", cur.v).commit(); try { save("cur", prev); } catch (IOException e) { return false; } cur = prev; prev = null; new File(dir, "prev.json").delete(); return true; }

    /** Игра запустилась: лишние файлы старых выпусков можно убрать. */
    synchronized void clean() {
        Set<String> keep = new HashSet<>(); for (Manifest m : new Manifest[] { cur, prev }) if (m != null) for (Manifest.Item i : m.byPath.values()) keep.add(i.sha);
        File[] l = files.listFiles(); if (l != null) for (File f : l) if (!keep.contains(f.getName().replace(".part", ""))) f.delete();
    }
    int starts() { return mem.getInt("starts", 0); } void starts(int n) { mem.edit().putInt("starts", n).commit(); } // запуски подряд без сигнала «готово»
    boolean asked() { return mem.getBoolean("mic", false); } void setAsked() { mem.edit().putBoolean("mic", true).apply(); }
}
