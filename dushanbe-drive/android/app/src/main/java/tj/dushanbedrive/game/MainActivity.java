package tj.dushanbedrive.game;

import android.Manifest.permission;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.AudioManager;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.ConsoleMessage;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import java.io.ByteArrayInputStream;
import java.net.URL;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** Экран загрузки ресурсов и сама игра. Игра открывается с адреса HOST, но файлы для него берутся с телефона, а не из сети. */
public class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net", HOME = "https://" + HOST + "/index.html"; private static final int MIC = 7;
    private final Handler ui = new Handler(Looper.getMainLooper()); private Store store; private FrameLayout root; private WebView web; private View panel; private TextView title, note, info; private ProgressBar bar; private Button yes, no;
    private Loader loader; private boolean busy, ready, playing; private PermissionRequest mic; private URL from; private Manifest target; private String extra;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); store = ((App) getApplication()).store; getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); setVolumeControlStream(AudioManager.STREAM_MUSIC);
        root = new FrameLayout(this); root.setBackgroundColor(Color.rgb(11, 15, 22)); setContentView(root); build(); full(); check();
    }

    // ---------- экран загрузки ----------
    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }
    private TextView text(float size, int color, boolean bold) { TextView t = new TextView(this); t.setTextSize(size); t.setTextColor(color); if (bold) t.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL)); return t; }
    private Button button(boolean main) { Button b = new Button(this); b.setAllCaps(false); b.setTextSize(16); b.setTextColor(main ? Color.rgb(16, 19, 26) : Color.WHITE); GradientDrawable g = new GradientDrawable(); g.setCornerRadius(dp(4)); g.setColor(main ? Color.rgb(242, 239, 232) : Color.argb(40, 255, 255, 255)); if (!main) g.setStroke(dp(1), Color.argb(90, 255, 255, 255)); b.setBackground(g); b.setStateListAnimator(null); b.setMinHeight(dp(48)); b.setPadding(dp(22), 0, dp(22), 0); return b; }
    private void build() {
        FrameLayout f = new FrameLayout(this); f.setClickable(true); ImageView pic = new ImageView(this); pic.setScaleType(ImageView.ScaleType.CENTER_CROP); try { Bitmap p = BitmapFactory.decodeStream(getAssets().open("core/w/data/title/poster_land.webp")); pic.setImageBitmap(p); } catch (Exception e) { /* останется тёмный фон */ }
        f.addView(pic, new FrameLayout.LayoutParams(-1, -1)); View shade = new View(this); shade.setBackground(new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, new int[] { Color.argb(235, 8, 11, 17), Color.argb(190, 8, 11, 17), Color.argb(20, 8, 11, 17) })); f.addView(shade, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout c = new LinearLayout(this); c.setOrientation(LinearLayout.VERTICAL); c.setGravity(Gravity.CENTER_VERTICAL); c.setPadding(dp(38), dp(16), dp(16), dp(16));
        TextView name = text(30, Color.WHITE, true); name.setText("DUSHANBE\nDRIVE"); name.setTypeface(Typeface.create("sans-serif-black", Typeface.NORMAL)); name.setLineSpacing(0, 0.95f); c.addView(name);
        title = text(18, Color.WHITE, true); title.setPadding(0, dp(18), 0, 0); c.addView(title); note = text(14, Color.rgb(200, 200, 196), false); note.setPadding(0, dp(4), 0, 0); note.setLineSpacing(0, 1.15f); c.addView(note);
        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal); bar.setMax(1000); LinearLayout.LayoutParams bl = new LinearLayout.LayoutParams(-1, dp(6)); bl.topMargin = dp(14); GradientDrawable g0 = new GradientDrawable(); g0.setColor(Color.argb(60, 255, 255, 255)); g0.setCornerRadius(dp(3)); GradientDrawable g1 = new GradientDrawable(); g1.setColor(Color.rgb(242, 194, 48)); g1.setCornerRadius(dp(3));
        android.graphics.drawable.LayerDrawable ld = new android.graphics.drawable.LayerDrawable(new android.graphics.drawable.Drawable[] { g0, new android.graphics.drawable.ClipDrawable(g1, Gravity.START, android.graphics.drawable.ClipDrawable.HORIZONTAL) }); ld.setId(0, android.R.id.background); ld.setId(1, android.R.id.progress); bar.setProgressDrawable(ld); c.addView(bar, bl);
        info = text(13, Color.rgb(200, 200, 196), false); info.setPadding(0, dp(8), 0, 0); info.setFontFeatureSettings("tnum"); c.addView(info);
        LinearLayout r = new LinearLayout(this); r.setPadding(0, dp(16), 0, 0); yes = button(true); no = button(false); r.addView(yes, new LinearLayout.LayoutParams(-2, dp(48))); LinearLayout.LayoutParams nl = new LinearLayout.LayoutParams(-2, dp(48)); nl.leftMargin = dp(10); r.addView(no, nl); c.addView(r);
        f.addView(c, new FrameLayout.LayoutParams(Math.min(dp(440), Math.max(getResources().getDisplayMetrics().widthPixels, getResources().getDisplayMetrics().heightPixels) * 6 / 10), -1)); panel = f; root.addView(f, new FrameLayout.LayoutParams(-1, -1));
    }
    private void show(String t, String n) { panel.setVisibility(View.VISIBLE); panel.bringToFront(); title.setText(t); note.setText(n); note.setVisibility(n.isEmpty() ? View.GONE : View.VISIBLE); bar.setVisibility(View.GONE); info.setVisibility(View.GONE); yes.setVisibility(View.GONE); no.setVisibility(View.GONE); }
    private void act(Button b, String t, Runnable r) { b.setText(t); b.setVisibility(View.VISIBLE); b.setOnClickListener(v -> r.run()); }
    private static String mb(long n) { return n < 1_048_576 ? Math.max(1, n / 1024) + " КБ" : String.format(new Locale("ru"), n < 104_857_600 ? "%.1f МБ" : "%.0f МБ", n / 1048576.0); }

    // ---------- проверка версии и докачка ----------
    /** Каждый запуск: спросить новый список файлов, а если сети нет — играть на том, что уже скачано. */
    private void check() {
        if (busy) return; busy = true; extra = null; show("Проверяю файлы игры", "");
        new Thread(() -> {
            Manifest m = null; URL u = null; Exception why = null;
            if (store.starts() >= 2 && store.rollback()) store.starts(0); // два запуска подряд не дошли до меню — последнее обновление плохое
            try { u = new URL(source()); m = Loader.fetch(u, 7000); if (!m.next.isEmpty() && !m.next.equals(u.toString())) { URL n = new URL(m.next); Manifest x = Loader.fetch(n, 7000); if (x.v >= m.v) { m = x; u = n; } } } catch (Exception e) { why = e; }
            final Manifest net = m; final URL src = u; final Exception err = why; ui.post(() -> { busy = false; from = src; plan(net, err); });
        }, "dd-check").start();
    }
    private String source() { String s = BuildConfig.TEST ? getIntent().getStringExtra("manifest") : null; if (s != null) getSharedPreferences("test", 0).edit().putString("manifest", s).apply(); return BuildConfig.TEST ? getSharedPreferences("test", 0).getString("manifest", BuildConfig.MANIFEST) : BuildConfig.MANIFEST; }
    private void plan(Manifest net, Exception err) {
        if (isFinishing()) return; if (net != null && net.minApp > BuildConfig.VERSION_CODE) { show("Нужна новая версия приложения", "Эта версия больше не подходит к серверу игры."); final String s = net.store; if (s.startsWith("https://") || s.startsWith("market://")) act(yes, "Обновить", () -> link(Uri.parse(s))); return; }
        target = net != null && net.v > store.cur.v && !store.isBad(net) ? net : store.cur; List<Manifest.Item> l = store.missing(target, extra);
        if (l.isEmpty()) { finishPlan(); return; } // всё уже на месте: ничего не качаем
        if (net == null) { if (target != store.cur || !store.missing(store.cur, null).isEmpty()) { offline(err); return; } }
        long n = 0; for (Manifest.Item i : l) n += i.size; final boolean first = store.used() == 0; final boolean canSkip = target != store.cur && store.missing(store.cur, null).isEmpty();
        show(first ? "Осталось скачать город" : extra != null ? target.pack(extra).name : store.missing(store.cur, null).isEmpty() ? "Вышло обновление " + target.name : "Нужно докачать файлы", mb(n) + (first ? ". Это нужно один раз, дальше скачивается только новое." : ".") + (metered() ? "\nВы на мобильном интернете: оператор может списать трафик." : "")); act(yes, "Скачать", () -> load(l)); if (canSkip) act(no, "Играть без обновления", this::start); else if (extra != null) act(no, "Не сейчас", this::hide);
    }
    private void offline(Exception e) { boolean net = online(); show(net ? "Сервер загрузки не отвечает" : "Нет интернета", (net ? "Попробуйте ещё раз чуть позже." : "Включите Wi‑Fi или мобильный интернет.") + " Скачанное не пропадёт." + (BuildConfig.TEST && e != null ? "\n" + e : "")); act(yes, "Повторить", this::check); }
    private void load(List<Manifest.Item> l) {
        if (busy) return; busy = true; final Loader d = loader = new Loader(store, target, from, l); show("Скачиваю", ""); bar.setVisibility(View.VISIBLE); info.setVisibility(View.VISIBLE); act(no, "Пауза", () -> d.stop = true);
        final Runnable tick = new Runnable() { public void run() { if (loader != d) return; long n = d.done.get(); double v = d.speed(); bar.setProgress((int) (n * 1000 / Math.max(1, d.total))); info.setText(n * 100 / Math.max(1, d.total) + "%  ·  осталось " + mb(Math.max(0, d.total - n)) + (v > 0 ? "  ·  " + mb((long) v) + "/с" : "")); ui.postDelayed(this, 300); } }; tick.run();
        new Thread(() -> { Exception e = null; try { d.run(); } catch (Exception x) { e = x; } final Exception err = e; ui.post(() -> { busy = false; loader = null; if (isFinishing()) return; if (err == null) { plan2(); return; }
            if (err instanceof InterruptedException) { show("Загрузка на паузе", "Скачано " + mb(d.done.get()) + " из " + mb(d.total) + "."); act(yes, "Продолжить", () -> load(store.missing(target, extra))); }
            else if (err instanceof Loader.Full) { show("Не хватает места", "Освободите ещё " + mb(((Loader.Full) err).lack) + " в памяти телефона."); act(yes, "Проверить снова", () -> load(store.missing(target, extra))); }
            else if (err instanceof SecurityException) { show("Файл не прошёл проверку", "Файлы на сервере загрузки повреждены, поэтому приложение их не взяло." + (store.missing(store.cur, null).isEmpty() ? " Прошлая версия игры цела." : "")); act(yes, "Повторить", this::check); if (store.missing(store.cur, null).isEmpty()) act(no, "Играть на прошлой", this::start); }
            else { show("Связь оборвалась", "Скачано " + mb(d.done.get()) + " из " + mb(d.total) + ". Продолжу с этого места." + (BuildConfig.TEST ? "\n" + err : "")); act(yes, "Продолжить", () -> load(store.missing(target, extra))); } }); }, "dd-load").start();
    }
    private void plan2() { List<Manifest.Item> l = store.missing(target, extra); if (!l.isEmpty()) { show("Не всё скачалось", "Осталось файлов: " + l.size()); act(yes, "Продолжить", () -> load(l)); return; } if (extra != null) store.want(extra); finishPlan(); }
    private void finishPlan() { try { store.adopt(target); } catch (Exception e) { show("Не удалось записать файлы", "Проверьте, есть ли место в памяти телефона."); act(yes, "Повторить", this::check); return; } if (extra != null && playing) { String id = extra; hide(); js("window.ddPack&&window.ddPack('" + id + "')"); } else start(); }
    private void hide() { extra = null; panel.setVisibility(View.GONE); }
    private void repair() { if (busy) return; busy = true; stopGame(); show("Проверяю файлы", ""); bar.setVisibility(View.VISIBLE); bar.setProgress(0); new Thread(() -> { int bad = store.verify((n, all) -> ui.post(() -> bar.setProgress(n * 1000 / Math.max(1, all)))); ui.post(() -> { busy = false; if (bad == 0 && store.missing(store.cur, null).isEmpty()) { show("Все файлы целы", ""); act(yes, "В игру", this::start); } else { show("Повреждено файлов: " + bad, "Скачаю их заново."); check(); } }); }, "dd-verify").start(); }

    private boolean online() { ConnectivityManager c = getSystemService(ConnectivityManager.class); NetworkCapabilities n = c.getNetworkCapabilities(c.getActiveNetwork()); return n != null && n.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET); }
    private boolean metered() { return online() && getSystemService(ConnectivityManager.class).isActiveNetworkMetered(); }

    // ---------- игра ----------
    private int chrome() { try { PackageInfo p = Build.VERSION.SDK_INT >= 26 ? WebView.getCurrentWebViewPackage() : getPackageManager().getPackageInfo("com.google.android.webview", 0); return p == null || p.versionName == null ? 0 : Integer.parseInt(p.versionName.split("\\.")[0]); } catch (Exception e) { return 999; } }
    @SuppressLint({ "SetJavaScriptEnabled", "AddJavascriptInterface" })
    private void start() {
        if (chrome() < 89) { show("Обновите Android System WebView", "Игре нужна версия 89 или новее, на телефоне " + chrome() + ". Обновление бесплатное."); act(yes, "Открыть магазин", () -> link(Uri.parse("market://details?id=com.google.android.webview"))); act(no, "Проверить снова", this::start); return; }
        stopGame(); show("Открываю игру", ""); ready = false; playing = true; store.starts(store.starts() + 1); if (BuildConfig.TEST) WebView.setWebContentsDebuggingEnabled(true); web = new WebView(this); web.setBackgroundColor(Color.rgb(11, 15, 22)); web.setOverScrollMode(View.OVER_SCROLL_NEVER); web.setVerticalScrollBarEnabled(false); web.setHorizontalScrollBarEnabled(false);
        WebSettings s = web.getSettings(); s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setMediaPlaybackRequiresUserGesture(false); s.setAllowFileAccess(false); s.setAllowContentAccess(false); s.setTextZoom(100); s.setSupportZoom(false); s.setGeolocationEnabled(false); s.setMixedContentMode(BuildConfig.TEST ? WebSettings.MIXED_CONTENT_ALWAYS_ALLOW : WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.addJavascriptInterface(new Bridge(), "DDApp"); web.setWebViewClient(new Files()); web.setWebChromeClient(new Chrome()); root.addView(web, 0, new FrameLayout.LayoutParams(-1, -1)); web.loadUrl(HOME); ui.postDelayed(late, BuildConfig.TEST ? 900000 : 90000);
    }
    private final Runnable late = () -> { if (!ready && playing) broken("Игра не открылась"); };
    private void broken(String why) { stopGame(); if (store.rollback()) { store.starts(0); show("Последнее обновление не подошло", "Вернул прошлую версию игры."); act(yes, "Играть", this::start); } else { show(why, "Закройте другие приложения и попробуйте снова."); act(yes, "Запустить снова", this::start); act(no, "Проверить файлы", this::repair); } }
    private void stopGame() { ui.removeCallbacks(late); playing = false; mic = null; if (web == null) return; root.removeView(web); web.destroy(); web = null; }
    private void js(String s) { if (web != null) web.evaluateJavascript(s, null); }
    private void link(Uri u) { try { startActivity(new Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (Exception e) { /* открыть нечем */ } }

    /** Файлы игры отдаём с телефона. Чего нет в подписанном списке, того для игры не существует. */
    private final class Files extends WebViewClient {
        @Override public WebResourceResponse shouldInterceptRequest(WebView w, WebResourceRequest r) {
            Uri u = r.getUrl(); if (!HOST.equals(u.getHost())) return null; String p = u.getPath() == null || u.getPath().equals("/") ? "index.html" : u.getPath().substring(1); Manifest.Item i = store.cur.byPath.get(p);
            try { if (i != null) return new WebResourceResponse(type(p), p.matches(".*\\.(html|js|css|json|txt)$") ? "utf-8" : null, 200, "OK", Map.of("Cache-Control", "no-store", "Content-Length", String.valueOf(i.size)), store.open(i)); } catch (Exception e) { android.util.Log.e("dd", "нет файла " + p, e); }
            return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
        }
        private String type(String p) { switch (p.substring(p.lastIndexOf('.') + 1)) { case "html": return "text/html"; case "js": return "text/javascript"; case "css": return "text/css"; case "json": return "application/json"; case "webp": return "image/webp"; case "jpg": return "image/jpeg"; case "png": return "image/png"; case "woff2": return "font/woff2"; case "glb": return "model/gltf-binary"; default: return "text/plain"; } }
        @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest r) { Uri u = r.getUrl(); if (HOST.equals(u.getHost())) return false; if ("https".equals(u.getScheme())) link(u); return true; } // чужие страницы — только в браузере
        @Override public boolean onRenderProcessGone(WebView w, RenderProcessGoneDetail d) { if (w == web) broken("Телефону не хватило памяти"); return true; }
    }
    private final class Chrome extends WebChromeClient {
        @Override public void onPermissionRequest(PermissionRequest r) { ui.post(() -> {
            if (!HOST.equals(r.getOrigin().getHost()) || r.getResources().length != 1 || !PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r.getResources()[0])) { r.deny(); return; } // только микрофон и только самой игре
            if (checkSelfPermission(permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) r.grant(r.getResources()); else { mic = r; store.setAsked(); requestPermissions(new String[] { permission.RECORD_AUDIO }, MIC); } }); }
        @Override public boolean onConsoleMessage(ConsoleMessage m) { if (BuildConfig.TEST) android.util.Log.i("dd-js", m.messageLevel() + " " + m.message() + " " + m.sourceId() + ":" + m.lineNumber()); return true; }
    }
    @Override public void onRequestPermissionsResult(int code, String[] p, int[] r) { if (code != MIC || mic == null) return; PermissionRequest m = mic; mic = null; if (r.length > 0 && r[0] == PackageManager.PERMISSION_GRANTED) m.grant(m.getResources()); else m.deny(); full(); }

    /** То, что игра может попросить у приложения. */
    final class Bridge {
        @JavascriptInterface public String server() { String s = store.cur.server; return s.isEmpty() ? BuildConfig.SERVER : s; }
        @JavascriptInterface public boolean canSetServer() { return BuildConfig.TEST; }
        @JavascriptInterface public String askMic() { return checkSelfPermission(permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED && store.asked() && !shouldShowRequestPermissionRationale(permission.RECORD_AUDIO) ? "forever" : ""; }
        @JavascriptInterface public String filesInfo() { return "Выпуск " + store.cur.name + ", приложение " + BuildConfig.VERSION_NAME + ", на телефоне " + mb(store.used()); }
        @JavascriptInterface public void repair() { ui.post(MainActivity.this::repair); }
        @JavascriptInterface public void exit() { ui.post(() -> { stopGame(); finishAndRemoveTask(); }); }
        @JavascriptInterface public void ready() { ui.post(() -> { if (!playing || ready) return; ready = true; ui.removeCallbacks(late); store.starts(0); panel.animate().alpha(0).setDuration(350).withEndAction(() -> { panel.setVisibility(View.GONE); panel.setAlpha(1); }); new Thread(store::clean, "dd-clean").start(); }); }
        @JavascriptInterface public boolean hasPack(String id) { return store.hasPack(id); }
        @JavascriptInterface public void getPack(String id) { ui.post(() -> { if (busy || store.cur.pack(id) == null) return; extra = id; target = store.cur; List<Manifest.Item> l = store.missing(target, id); long n = 0; for (Manifest.Item i : l) n += i.size; if (l.isEmpty()) { finishPlan(); return; } if (from == null) try { from = new URL(source()); } catch (Exception e) { return; } show(target.pack(id).name, "Нужно скачать " + mb(n) + "."); act(yes, "Скачать", () -> load(l)); act(no, "Не сейчас", MainActivity.this::hide); }); }
    }

    // ---------- окно ----------
    private void full() {
        if (Build.VERSION.SDK_INT >= 30) { WindowInsetsController c = getWindow().getInsetsController(); getWindow().setDecorFitsSystemWindows(false); if (c != null) { c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE); c.hide(WindowInsets.Type.systemBars()); } }
        else old();
    }
    @SuppressWarnings("deprecation") private void old() { getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION); }
    @Override public void onWindowFocusChanged(boolean f) { super.onWindowFocusChanged(f); if (f) full(); }
    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); }
    @Override protected void onPause() { super.onPause(); if (web != null) web.onPause(); }
    @Override protected void onResume() { super.onResume(); if (web != null) web.onResume(); full(); }
    @Override protected void onDestroy() { if (loader != null) loader.stop = true; stopGame(); super.onDestroy(); }
    /** «Назад»: закрыть открытую панель в игре; закрывать нечего — свернуть приложение, а не выйти. */
    @SuppressWarnings("deprecation") @SuppressLint("GestureBackNavigation") @Override public void onBackPressed() { if (web == null || !ready) { moveTaskToBack(true); return; } web.evaluateJavascript("!!(window.ddBack&&window.ddBack())", v -> { if (!"true".equals(v)) moveTaskToBack(true); }); }
}
