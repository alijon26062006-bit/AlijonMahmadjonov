package tj.dushanbedrive.game;

import android.app.Activity;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

/** Экран загрузки обычными видами Android. Такой же по смыслу класс во flutter/ рисует его на Flutter. */
final class Panel {
    private final Activity a; private final View panel; private final TextView title, note, info; private final ProgressBar bar; private final Button yes, no;

    private int dp(float v) { return Math.round(v * a.getResources().getDisplayMetrics().density); }
    private TextView text(float size, int color, boolean bold) { TextView t = new TextView(a); t.setTextSize(size); t.setTextColor(color); if (bold) t.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL)); return t; }
    private Button button(boolean main) { Button b = new Button(a); b.setAllCaps(false); b.setTextSize(16); b.setTextColor(main ? Color.rgb(16, 19, 26) : Color.WHITE); GradientDrawable g = new GradientDrawable(); g.setCornerRadius(dp(4)); g.setColor(main ? Color.rgb(242, 239, 232) : Color.argb(40, 255, 255, 255)); if (!main) g.setStroke(dp(1), Color.argb(90, 255, 255, 255)); b.setBackground(g); b.setStateListAnimator(null); b.setMinHeight(dp(48)); b.setPadding(dp(22), 0, dp(22), 0); return b; }
    Panel(Activity a, FrameLayout root) {
        this.a = a;
        FrameLayout f = new FrameLayout(a); f.setClickable(true); ImageView pic = new ImageView(a); pic.setScaleType(ImageView.ScaleType.CENTER_CROP); try { Bitmap p = BitmapFactory.decodeStream(a.getAssets().open("core/w/data/title/poster_land.webp")); pic.setImageBitmap(p); } catch (Exception e) { /* останется тёмный фон */ }
        f.addView(pic, new FrameLayout.LayoutParams(-1, -1)); View shade = new View(a); shade.setBackground(new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, new int[] { Color.argb(235, 8, 11, 17), Color.argb(190, 8, 11, 17), Color.argb(20, 8, 11, 17) })); f.addView(shade, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout c = new LinearLayout(a); c.setOrientation(LinearLayout.VERTICAL); c.setGravity(Gravity.CENTER_VERTICAL); c.setPadding(dp(38), dp(16), dp(16), dp(16));
        TextView name = text(30, Color.WHITE, true); name.setText("DUSHANBE\nDRIVE"); name.setTypeface(Typeface.create("sans-serif-black", Typeface.NORMAL)); name.setLineSpacing(0, 0.95f); c.addView(name);
        title = text(18, Color.WHITE, true); title.setPadding(0, dp(18), 0, 0); c.addView(title); note = text(14, Color.rgb(200, 200, 196), false); note.setPadding(0, dp(4), 0, 0); note.setLineSpacing(0, 1.15f); c.addView(note);
        bar = new ProgressBar(a, null, android.R.attr.progressBarStyleHorizontal); bar.setMax(1000); LinearLayout.LayoutParams bl = new LinearLayout.LayoutParams(-1, dp(6)); bl.topMargin = dp(14); GradientDrawable g0 = new GradientDrawable(); g0.setColor(Color.argb(60, 255, 255, 255)); g0.setCornerRadius(dp(3)); GradientDrawable g1 = new GradientDrawable(); g1.setColor(Color.rgb(242, 194, 48)); g1.setCornerRadius(dp(3));
        android.graphics.drawable.LayerDrawable ld = new android.graphics.drawable.LayerDrawable(new android.graphics.drawable.Drawable[] { g0, new android.graphics.drawable.ClipDrawable(g1, Gravity.START, android.graphics.drawable.ClipDrawable.HORIZONTAL) }); ld.setId(0, android.R.id.background); ld.setId(1, android.R.id.progress); bar.setProgressDrawable(ld); c.addView(bar, bl);
        info = text(13, Color.rgb(200, 200, 196), false); info.setPadding(0, dp(8), 0, 0); info.setFontFeatureSettings("tnum"); c.addView(info);
        LinearLayout r = new LinearLayout(a); r.setPadding(0, dp(16), 0, 0); yes = button(true); no = button(false); r.addView(yes, new LinearLayout.LayoutParams(-2, dp(48))); LinearLayout.LayoutParams nl = new LinearLayout.LayoutParams(-2, dp(48)); nl.leftMargin = dp(10); r.addView(no, nl); c.addView(r);
        f.addView(c, new FrameLayout.LayoutParams(Math.min(dp(440), Math.max(a.getResources().getDisplayMetrics().widthPixels, a.getResources().getDisplayMetrics().heightPixels) * 6 / 10), -1)); panel = f; root.addView(f, new FrameLayout.LayoutParams(-1, -1));
    }

    void show(String t, String n) { panel.animate().cancel(); panel.setAlpha(1); panel.setVisibility(View.VISIBLE); panel.bringToFront(); title.setText(t); note.setText(n); note.setVisibility(n.isEmpty() ? View.GONE : View.VISIBLE); bar.setVisibility(View.GONE); info.setVisibility(View.GONE); yes.setVisibility(View.GONE); no.setVisibility(View.GONE); }
    void yes(String t, Runnable r) { act(yes, t, r); }
    void no(String t, Runnable r) { act(no, t, r); }
    private void act(Button b, String t, Runnable r) { b.setText(t); b.setVisibility(View.VISIBLE); b.setOnClickListener(v -> r.run()); }
    void progress(int n) { bar.setVisibility(View.VISIBLE); bar.setProgress(n); } // из 1000
    void info(String t) { info.setVisibility(View.VISIBLE); info.setText(t); }
    void hide() { panel.animate().alpha(0).setDuration(350).withEndAction(() -> { panel.setVisibility(View.GONE); panel.setAlpha(1); }); }
    void live(boolean on) { }
    void close() { }
}
