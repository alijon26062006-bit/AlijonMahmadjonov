// A failed import stops game.js before it can start the file installer.
// A fresh document discards the browser's failed module graph for this tab.
(() => {
  const status = document.querySelector('#load p');
  const key = 'dushanbe-boot:' + location.pathname;
  const start = performance.now();
  let failed = false, retry;
  function stop() {
    clearInterval(clock);
    clearTimeout(retry);
    document.removeEventListener('load', entry, true);
    document.removeEventListener('error', entry, true);
    window.removeEventListener('online', update);
    window.removeEventListener('offline', update);
    if (window.App) {
      try { sessionStorage.removeItem(key); } catch {}
    }
  }
  function update() {
    if (window.App) return stop();
    if (navigator.onLine === false) {
      clearTimeout(retry);
      retry = null;
      status.textContent = 'Жду подключения к интернету';
      return;
    }
    if (!failed) {
      const seconds = Math.floor((performance.now() - start) / 1000);
      status.textContent = seconds < 3 ? 'Запускаю игру' : 'Загружаю код игры · ' + seconds + ' с';
      return;
    }
    if (retry) return;
    let attempt = 2;
    try { attempt = Number(sessionStorage.getItem(key)); } catch {}
    if (attempt !== 0 && attempt !== 1) {
      status.textContent = 'Код игры не загрузился. Проверьте интернет и обновите страницу.';
      return stop();
    }
    status.textContent = 'Повторяю загрузку кода игры · ' + (attempt + 1) + ' из 2';
    retry = setTimeout(() => {
      if (window.App) return stop();
      if (navigator.onLine === false) return update();
      stop();
      try { sessionStorage.setItem(key, String(attempt + 1)); }
      catch {
        status.textContent = 'Код игры не загрузился. Обновите страницу.';
        return;
      }
      location.reload();
    }, attempt ? 3500 : 1200);
  }
  function entry(event) {
    if (event.target.id !== 'game-entry') return;
    if (event.type === 'load' || window.App) return stop();
    failed = true;
    update();
  }
  const clock = setInterval(update, 1000);
  document.addEventListener('load', entry, true);
  document.addEventListener('error', entry, true);
  window.addEventListener('online', update);
  window.addEventListener('offline', update);
})();
