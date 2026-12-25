package tj.dushanbedrive.game;

import android.app.Application;

/** Живёт дольше экрана: загрузка не начинается заново, если экран пересоздан. */
public class App extends Application {
    Store store;
    @Override public void onCreate() { super.onCreate(); store = new Store(this); }
}
