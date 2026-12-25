package tj.dushanbedrive.game;

import android.app.Activity;
import android.view.View;
import android.widget.FrameLayout;
import io.flutter.FlutterInjector;
import io.flutter.embedding.android.FlutterTextureView;
import io.flutter.embedding.android.FlutterView;
import io.flutter.embedding.engine.FlutterEngine;
import io.flutter.embedding.engine.dart.DartExecutor;
import io.flutter.plugin.common.MethodChannel;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;

/** Экран загрузки на Flutter (flutter/lib/main.dart). Пока идёт игра, Flutter выключен и память не занимает. */
final class Panel {
    private final Activity a; private final FrameLayout root; private final Map<String, Object> state = new HashMap<>();
    private FlutterEngine engine; private FlutterView view; private MethodChannel channel; private Runnable yes, no; private boolean live, closing;

    Panel(Activity a, FrameLayout root) { this.a = a; this.root = root; }

    private void open() {
        if (engine != null) return;
        engine = new FlutterEngine(a.getApplicationContext()); channel = new MethodChannel(engine.getDartExecutor().getBinaryMessenger(), "tj.dushanbedrive/screen");
        channel.setMethodCallHandler((c, r) -> {
            switch (c.method) {
                case "hello": r.success(new HashMap<>(state)); break;
                case "poster": try (InputStream in = a.getAssets().open("core/w/data/title/poster_land.webp")) { r.success(Store.read(in)); } catch (Exception e) { r.success(null); } break;
                case "yes": r.success(null); if (yes != null && !closing) yes.run(); break;
                case "no": r.success(null); if (no != null && !closing) no.run(); break;
                default: r.notImplemented();
            }
        });
        engine.getDartExecutor().executeDartEntrypoint(new DartExecutor.DartEntrypoint(FlutterInjector.instance().flutterLoader().findAppBundlePath(), "main"));
        view = new FlutterView(a, new FlutterTextureView(a)); view.attachToFlutterEngine(engine); root.addView(view, new FrameLayout.LayoutParams(-1, -1)); view.requestApplyInsets(); live(live);
    }
    private void send() { if (channel != null) channel.invokeMethod("state", new HashMap<>(state)); }

    void show(String t, String n) { closing = false; if (view != null) { view.animate().cancel(); view.setAlpha(1); } yes = no = null; state.clear(); state.put("title", t); state.put("note", n); open(); view.bringToFront(); send(); }
    void yes(String t, Runnable r) { yes = r; state.put("yes", t); send(); }
    void no(String t, Runnable r) { no = r; state.put("no", t); send(); }
    void progress(int n) { state.put("progress", n); send(); } // из 1000
    void info(String t) { state.put("info", t); send(); }
    void hide() { if (view == null) return; closing = true; view.animate().alpha(0).setDuration(350).withEndAction(this::close); }
    void live(boolean on) { live = on; if (engine == null) return; if (on) engine.getLifecycleChannel().appIsResumed(); else engine.getLifecycleChannel().appIsPaused(); }
    void close() { if (engine == null) return; closing = false; engine.getLifecycleChannel().appIsDetached(); channel.setMethodCallHandler(null); view.detachFromFlutterEngine(); root.removeView((View) view); engine.destroy(); engine = null; view = null; channel = null; }
}
