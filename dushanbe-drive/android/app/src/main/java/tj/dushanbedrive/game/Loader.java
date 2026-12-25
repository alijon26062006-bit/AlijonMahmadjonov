package tj.dushanbedrive.game;

import android.os.SystemClock;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.RandomAccessFile;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.List;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicLong;

/** Качает файлы в четыре потока. Обрыв не страшен: начатый файл продолжается с того же байта, готовый сверяется по SHA-256. */
final class Loader {
    static final class Full extends IOException { final long lack; Full(long n) { super("мало места"); lack = n; } }
    private static final int THREADS = 4, TRIES = 6;
    final long total; final AtomicLong done = new AtomicLong(); volatile boolean stop; private volatile Exception fail; private final Store store; private final Manifest m; private final URL from; private final ConcurrentLinkedQueue<Manifest.Item> q;
    private long lastAt, lastDone; private double speed;

    Loader(Store s, Manifest m, URL from, List<Manifest.Item> l) { store = s; this.m = m; this.from = from; q = new ConcurrentLinkedQueue<>(l); long n = 0; for (Manifest.Item i : l) { n += i.size; done.addAndGet(Math.min(part(i).length(), i.size)); } total = n; }
    private File part(Manifest.Item i) { return new File(store.files, i.sha + ".part"); }

    static HttpURLConnection open(URL u, int wait) throws IOException { if (!"https".equals(u.getProtocol()) && !BuildConfig.TEST) throw new IOException("нужен https"); HttpURLConnection c = (HttpURLConnection) u.openConnection(); c.setConnectTimeout(wait); c.setReadTimeout(wait); c.setRequestProperty("User-Agent", "DushanbeDrive/" + BuildConfig.VERSION_CODE); c.setRequestProperty("Accept-Encoding", "identity"); return c; }
    /** Новый список файлов; подпись проверяет сам Manifest. */
    static Manifest fetch(URL u, int wait) throws Exception { return new Manifest(get(u, wait), new String(get(new URL(u.toString().replaceAll("\\.json$", ".sig")), wait), "UTF-8")); }
    private static byte[] get(URL u, int wait) throws IOException { HttpURLConnection c = open(u, wait); c.setUseCaches(false); try { if (c.getResponseCode() != 200) throw new IOException("ответ " + c.getResponseCode()); return Store.read(c.getInputStream()); } finally { c.disconnect(); } }

    void run() throws Exception {
        long lack = total - done.get() + 60_000_000L - store.free(); if (lack > 0) throw new Full(lack);
        Thread[] t = new Thread[THREADS]; for (int i = 0; i < THREADS; i++) { t[i] = new Thread(this::work, "dd-load-" + i); t[i].start(); } for (Thread x : t) x.join(); if (fail != null) throw fail; if (stop) throw new InterruptedException();
    }
    private void work() { Manifest.Item i; while (!stop && fail == null && (i = q.poll()) != null) try { one(i); } catch (Exception e) { if (fail == null) fail = e; } }

    private void one(Manifest.Item i) throws Exception {
        File p = part(i); int bad = 0; long best = p.length(); // пока файл растёт, обрывы не считаются: на слабом интернете их бывает много
        for (int n = 1; ; n++) try {
            grab(i, p); if (stop) return;
            if (!i.sha.equals(Store.sha(new java.io.FileInputStream(p)))) { done.addAndGet(-Math.min(p.length(), i.size)); p.delete(); if (++bad > 2) throw new SecurityException("файл " + i.path + " повреждён на сервере"); continue; }
            if (!p.renameTo(store.file(i))) throw new IOException("не удалось сохранить файл"); return;
        } catch (IOException e) { if (stop) return; if (p.length() > best) { best = p.length(); n = 0; } if (n >= TRIES || fail != null) throw e; Thread.sleep(Math.min(8000, 500L << n)); }
    }
    private void grab(Manifest.Item i, File p) throws Exception {
        long have = p.length(); if (have > i.size) { p.delete(); done.addAndGet(-i.size); have = 0; } if (have == i.size) return;
        HttpURLConnection c = open(m.url(i, from), 15000); if (have > 0) c.setRequestProperty("Range", "bytes=" + have + "-");
        try {
            int code = c.getResponseCode(); if (code == 200 && have > 0) { done.addAndGet(-have); have = 0; } else if (code != 200 && code != 206) throw new IOException("ответ сервера " + code);
            try (InputStream in = c.getInputStream(); RandomAccessFile o = new RandomAccessFile(p, "rw")) { o.setLength(have); o.seek(have); byte[] b = new byte[32768]; int n; while ((n = in.read(b)) > 0) { if (stop) return; if (have + n > i.size) throw new IOException("файл длиннее обещанного"); o.write(b, 0, n); have += n; done.addAndGet(n); } }
            if (have < i.size) throw new IOException("связь оборвалась");
        } finally { c.disconnect(); }
    }
    /** Байт в секунду, сглажено. */
    double speed() { long t = SystemClock.elapsedRealtime(), d = done.get(); if (lastAt == 0) { lastAt = t; lastDone = d; return 0; } if (t - lastAt > 700) { double v = Math.max(0, (d - lastDone) * 1000.0 / (t - lastAt)); speed = speed == 0 ? v : speed * 0.6 + v * 0.4; lastAt = t; lastDone = d; } return speed; }
}
