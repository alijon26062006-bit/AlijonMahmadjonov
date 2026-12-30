import { box } from './cache.js';
// Запуск игры и вход: версия, сервер, файлы, аккаунт. Каждая отметка ставится, только когда шаг и правда пройден.
const G = '<svg viewBox="0 0 48 48" width="20" height="20" aria-hidden="true"><path fill="#EA4335" d="M24 9.500c3.540 0 6.710 1.220 9.210 3.600l6.850-6.850C35.900 2.380 30.470 0 24 0 14.620 0 6.510 5.380 2.560 13.220l7.980 6.190C12.430 13.720 17.740 9.500 24 9.500z"/><path fill="#4285F4" d="M46.980 24.550c0-1.570-.15-3.090-.38-4.550H24v9.020h12.940c-.58 2.960-2.260 5.480-4.780 7.180l7.730 6c4.510-4.180 7.090-10.360 7.090-17.650z"/><path fill="#FBBC05" d="M10.530 28.590c-.48-1.450-.76-2.990-.76-4.590s.27-3.140.76-4.590l-7.980-6.190C.92 16.460 0 20.120 0 24c0 3.880.92 7.540 2.560 10.780l7.970-6.190z"/><path fill="#34A853" d="M24 48c6.480 0 11.930-2.130 15.890-5.810l-7.730-6c-2.150 1.450-4.920 2.300-8.160 2.300-6.260 0-11.570-4.220-13.470-9.910l-7.980 6.190C6.510 42.620 14.620 48 24 48z"/></svg>';
const NEWS = [['Новое', 'Аэропорт Душанбе: терминал, самолёты по расписанию и своя работа. Ворота с проспекта Айни.'], ['Новое', 'Больше трёхсот работ в тридцати направлениях. Меню → Работа.'], ['Новое', 'Навыки растут от того, что вы делаете: ездите, чините, лечите. Меню → Навыки.']];
const TIPS = [['Подсказка', 'Подъезжайте к точке медленно: на остановке заказ засчитывается быстрее.'], ['Подсказка', 'Пристегнитесь до поста ГАИ, а не после.'], ['Подсказка', 'Штраф можно оплатить сразу за половину цены.'], ['Подсказка', 'Чем выше навык «Ремонт», тем дешевле починка своей машины.'], ['Подсказка', 'Рядом с другим игроком включите микрофон, и он вас услышит.'], ['Подсказка', 'Ручник и поворот руля пускают машину в занос. Навык растёт сам.'], ['Подсказка', 'Свою музыку можно включить кнопкой «Музыка» под «Ещё».'], ['Подсказка', 'Если игра идёт тяжело, выберите в настройках картинку попроще.'], ['Подсказка', 'Устали бежать? Навык «Выносливость» растёт от ходьбы и бега.'], ['Подсказка', 'Оружие в руках на улице пугает людей: прохожие сообщат в полицию.']];
export function install(UI, { I, $, esc, money, nid }) {
  const P = UI.prototype, L = () => $('#load'), pause = ms => new Promise(q => setTimeout(q, ms)), when = t => { const m = (Date.now() - t) / 6e4; return m < 2 ? 'только что' : m < 60 ? `${m | 0} мин назад` : m < 1440 ? `${m / 60 | 0} ч назад` : new Date(t).toLocaleDateString('ru', { day: 'numeric', month: 'long' }); };
  // 0 ждёт, 1 идёт, 2 готово, 3 не вышло
  P.step = function (i, s) { const e = L().querySelectorAll('.stp1 li')[i]; if (e) e.className = ['', 'run', 'ok', 'no'][s]; };
  const load = P.load; P.load = function (p, t) { const v = Math.max(p, this.lp || 0); load.call(this, v, t); this.lp = p >= 1 ? 0 : p; this.count(v); if (!this.tipT && !L().classList.contains('off')) this.tips(); };
  // проценты — та же доля загруженного, что и у полоски: цифра только догоняет её
  P.count = function (v) { const e = $('#load .pct'); if (!e) return; this.pw = v; if (this.pr1) return; const go = () => { const n = this.pn || 0, w = this.pw * 100, x = this.pn = w > n ? Math.min(w, n + Math.max(.6, (w - n) * .14)) : w; e.textContent = Math.floor(x) + '%'; this.pr1 = Math.abs(w - x) > .4 && !L().classList.contains('off') ? requestAnimationFrame(go) : 0; if (!this.pr1) e.textContent = Math.round(w) + '%'; }; this.pr1 = requestAnimationFrame(go); };
  // подсказки меняются, пока идёт загрузка; первой — то, что нового в игре
  P.tips = function () { const e = $('#load .tip'); if (!e) return; const l = [...TIPS].sort(() => Math.random() - .5); l.unshift(NEWS[Math.random() * NEWS.length | 0]); let i = 0; const show = () => { if (L().classList.contains('off')) { clearInterval(this.tipT); this.tipT = 0; return; } const [k, t] = l[i++ % l.length]; e.classList.remove('in'); setTimeout(() => { e.innerHTML = `<b>${k}</b>${t}`; e.classList.add('in'); }, 220); }; show(); this.tipT = setInterval(show, 5200); };
  // ответ обещания — аккаунт открыт (или человек сам выбрал игру без сети). fresh: 1 — пришло обновление, страница перезагружается
  P.launch = function () {
    const a = this.a, n = a.net; let go; this.fresh = new Promise(q => { go = q; }); this.step(0, 1); this.load(.02, 'Проверяю версию игры');
    return (async () => {
      for (let i = 0; ; i++) { const j = await n.hello(); if (j) break; this.step(0, 3); this.step(1, 3); if (await this.noServer(i)) { this.offl = 1; n.start(); go(0); return; } this.step(0, 1); }
      if (n.newer && n.renew()) { this.load(1, 'Вышло обновление, загружаю новую версию'); go(1); return new Promise(() => { }); }
      this.step(0, 2); this.step(1, 2);
      if (!await this.installFiles()) { go(1); return; }
      this.step(3, 1);
      n.start(); go(0);
      await n.ready; this.step(1, 2); this.step(3, 2);
    })();
  };
  P.installFiles = async function () {
    const n = this.a.net;
    const mb = bytes => (bytes / 1e6).toFixed(1).replace('.', ',');
    this.step(2, 1);
    this.load(.03, 'Проверяю файлы игры');
    let lastChange=performance.now();
    const progress = (saved, total, count, files) => {
      lastChange=performance.now();
      if(!files || !total || box.bad)return;
      const label = count === files ? 'Проверяю сохранённые файлы' :
        'Сохраняю игру и все города · '+mb(saved)+' из '+mb(total)+' МБ';
      // The percentage and the byte counter must describe the same file set.
      const fraction = saved / total;
      cancelAnimationFrame(this.pr1);
      this.pr1 = 0;
      this.pn = fraction * 100;
      this.lp = fraction;
      load.call(this, fraction, label);
      $('#load .pct').textContent = (count === files ? 100 : Math.floor(this.pn)) + '%';
    };
    for(let attempt=0; ;attempt++) {
      lastChange=performance.now();
      const timer=setInterval(()=>{
        const seconds=Math.floor((performance.now()-lastChange)/1000);
        if(seconds<3 || !box.busy)return;
        const [saved,total]=box.progress;
        const status=navigator.onLine===false?'Жду подключения':'Ожидание файла · '+seconds+' с';
        $('#load p').textContent=status+' · '+mb(saved)+' из '+mb(total)+' МБ';
      },1000);
      const installed=await box.install(progress).finally(()=>clearInterval(timer));
      if(installed) {
        this.step(2, 2);
        this.load(1, 'Все файлы игры сохранены');
        return true;
      }
      if(box.reason==='version') {
        await n.hello();
        if(n.newer && n.renew())return false;
      }
      // A browser with blocked or exhausted storage can still play online.
      // Keep all completed files, and automatically repair the rest next time.
      const storage=box.reason==='unavailable' || box.reason==='space' ||
        (box.reason==='storage' && attempt>0);
      const reachable=attempt>0 && navigator.onLine!==false && !storage && await n.hello();
      if(storage || reachable) {
        const problem=box.reason==='space'?'Мало места для кэша':
          storage?'Кэш недоступен':'Сохранены не все файлы';
        this.load(this.lp,problem+'. Запускаю игру по сети');
        this.cacheNotice=problem;
        return true;
      }
      this.step(2, 3);
      this.load(this.lp,box.bad);
      await new Promise(resolve=>{
        const resume=()=>{
          clearTimeout(delay);
          removeEventListener('online',resume);
          resolve();
        };
        const delay=setTimeout(resume,Math.min(15000,1500*2**attempt));
        addEventListener('online',resume);
      });
      this.step(2, 1);
      this.load(this.lp,'Проверяю сохранённые файлы');
    }
  };
  // сервера нет: честно пишем об этом, пробуем сами и по кнопке. true — играть без сети
  P.noServer = function (i) { return new Promise(ok => { const a = this.a, e = $('.ent', L()), known = !!a.save.num; let s = 8, t; this.ask(1); this.load(.02, navigator.onLine === false ? 'Нет интернета' : 'Сервер не отвечает');
    e.innerHTML = `<div class="card en"><h2>${navigator.onLine === false ? 'Нет интернета' : 'Сервер не отвечает'}</h2><p class="note">${navigator.onLine === false ? 'Включите мобильный интернет или Wi-Fi.' : 'Интернет есть, но игра не получила ответ. Сервер мог перезапускаться.'} Ваши деньги и машины хранятся на сервере и никуда не делись.</p><button class="btn a" data-k="go">Повторить</button>${known ? '<button class="btn" data-k="off">Покататься без сети</button><p class="note">Без сети деньги и опыт не начисляются, магазин закрыт.</p>' : ''}</div>`;
    const end = v => { clearInterval(t); this.ask(0); ok(v); }, b = $('[data-k=go]', e); t = setInterval(() => { if (--s <= 0) end(false); else b.textContent = `Повторить · ${s}`; }, 1000); this.tap(e, { '[data-k]': q => end(q.dataset.k === 'off') }); }); };
  P.ask = function (on) { const l = L(); l.classList.remove('off'); l.classList.toggle('ask', !!on); $('.ent', l).hidden = !on; };
  P.nolink = function () { if (this.a.ready || this.offl) return; this.step(1, 3); this.step(3, 0); if (!L().classList.contains('ask')) this.load(this.lp || .02, 'Нет связи с сервером, подключаюсь снова'); };

  // выбор входа: гость, Google, логин, код. Показывается, когда этот телефон серверу не знаком
  P.enter = async function (say) {
    const a = this.a, n = a.net; if (a.state === 'city') { await a.quit(); say ||= 'Этот вход закрыли с другого устройства. Войдите снова.'; } if (n.gid === undefined) await n.hello(); this.step(1, 2); this.close(); this.ask(1);
    const e = $('.ent', L()), old = n.keys.filter(q => q.k !== n.key()); say ||= n.said || ''; n.said = '';
    e.innerHTML = `<div class="card en"><h2>Вход в игру</h2>${n.gid ? `<button class="btn gg1" data-k="g">${G}<span>Войти через Google</span></button>` : ''}<button class="btn ${n.gid ? '' : 'a'}" data-k="guest">Продолжить как гость</button><p class="note">Гостевой прогресс хранится на сервере, но открыть его можно только с этого телефона. Чтобы не потерять его, потом привяжите ${n.gid ? 'Google' : 'логин и пароль'}. <a href="privacy.html" target="_blank" rel="noopener" style="color:var(--a)">Какие данные хранит игра</a></p><div class="two"><button class="btn" data-k="pass">Логин и пароль</button><button class="btn" data-k="code">Код от поддержки</button></div>${old.length ? `<h3>Аккаунты на этом телефоне</h3>${old.map((q, i) => `<button class="btn ac1" data-a="${i}"><span><b>${esc(q.name || 'Без имени')}</b><small>${esc(q.g)} · ID ${nid(q.num)}</small></span>${I('r')}</button>`).join('')}` : ''}<p class="note err" role="alert" ${say ? '' : 'hidden'}>${esc(say)}</p></div>`;
    const err = t => { const q = $('.err', e); if (q) { q.hidden = !t; q.textContent = t || ''; } }, busy = on => e.querySelectorAll('button').forEach(b => { b.disabled = on; });
    this.tap(e, { '[data-a]': b => { this.wait1('Открываю аккаунт'); n.turn(old[b.dataset.a].k); }, '[data-k]': async b => { const k = b.dataset.k; err(''); if (k === 'pass' || k === 'code') return this.login(k); busy(true); const r = k === 'g' ? { ge: await n.google('in') } : await n.guest(); if (r.ge) { busy(false); err(r.ge); } } });
  };
  P.wait1 = function (t) { this.ask(0); if (this.a.ready) this.load(.9, t); };
  // вход в уже существующий аккаунт. Гостевой, если он был, остаётся в списке этого телефона
  P.login = function (k) {
    const a = this.a, n = a.net, e = $('.ent', L()), F = { pass: ['Логин и пароль', '', [['login', 'text', 'Логин', 'username'], ['pass', 'password', 'Пароль', 'current-password']], 'Войти'], rec: ['Забыли пароль', 'Код восстановления вам показали, когда вы сохраняли аккаунт.', [['login', 'text', 'Логин', 'username'], ['code', 'text', 'Код восстановления', 'off'], ['pass', 'password', 'Новый пароль, от 6 знаков', 'new-password']], 'Сменить пароль и войти'], code: ['Код от поддержки', 'Если потеряли телефон, напишите в поддержку. После проверки вам дадут одноразовый код на 48 часов.', [['id', 'text', 'ID игрока', 'off'], ['code', 'text', 'Код', 'off']], 'Войти'] }, [t, note, L1, bt] = F[k];
    e.innerHTML = `<form class="card en acc"><h2>${t}</h2>${note ? `<p class="note">${note}</p>` : ''}${L1.map(([i, ty, ph, ac]) => `<input name="${i}" type="${ty}" placeholder="${ph}" aria-label="${ph}" autocomplete="${ac}" autocapitalize="none" spellcheck="false" maxlength="100">`).join('')}<p class="note err" role="alert" hidden></p><button class="btn a" type="submit">${bt}</button><div class="two"><button class="btn" type="button" data-k="back">Назад</button>${k === 'pass' ? '<button class="btn" type="button" data-k="rec">Забыли пароль</button>' : ''}</div></form>`;
    const f = $('form', e), er = $('.err', e), b = $('[type=submit]', e); this.tap(e, { '[data-k]': q => q.dataset.k === 'rec' ? this.login('rec') : this.enter() });
    f.addEventListener('submit', async ev => { ev.preventDefault(); if (b.disabled) return; b.disabled = true; er.hidden = true; const o = { g: k, auth: n.mk() }; for (const [i] of L1) o[i] = f.elements[i].value.trim(); const r = await n.gate(o); if (r.you) { if (r.code) this.later = () => this.code(r.code); this.after(); return; } if (!f.isConnected) return; b.disabled = false; er.hidden = false; er.textContent = r.ge || 'Не получилось'; });
  };
  // сервер открыл аккаунт
  P.entered = function (m) { const a = this.a; this.offl = 0; if (m.linked) this.say1 = ['Google привязан', 'Прогресс откроется на любом устройстве']; this.ask(0); if (!a.ready) return; this.loaded(); if (a.state === 'menu') { a.look1 = ''; this.home(); } };
  P.banned = function (b) { const a = this.a, n = a.net, f = async () => { if (a.state === 'city') await a.quit(); this.close(); this.ask(1); const e = $('.ent', L()); e.innerHTML = `<div class="card en"><h2>Аккаунт заблокирован</h2><p class="note">Причина: <b>${esc(b.why)}</b><br>${b.till ? `До ${new Date(b.till).toLocaleString('ru', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}` : 'Без срока'}<br>ID ${nid(b.id)}</p><p class="note">${b.support ? `Если это ошибка, напишите: <b>${esc(b.support)}</b> и назовите ID.` : 'Если это ошибка, напишите владельцу игры и назовите ID.'}</p><button class="btn" data-k>Другой аккаунт</button></div>`; this.tap(e, { '[data-k]': () => n.fresh() }); }; f(); };
  // после входа: то, что ждало открытия лобби
  P.after = function () { const a = this.a, n = a.net; if (!a.ready || a.state !== 'menu') return;
    if(this.cacheNotice) {
      this.toast(this.cacheNotice,'Игра загрузит недостающие файлы по сети');
      this.cacheNotice='';
    } if (this.say1) { this.toast(...this.say1); this.say1 = null; } if (n.clash) { const c = n.clash; n.clash = null; return this.clash(c); } if (n.said) { this.toast('Вход через Google', n.said); n.said = ''; } if (this.later) { const f = this.later; this.later = null; f(); } };
  // этот Google уже чей-то: ничего не сливаем, предлагаем войти туда; нынешний остаётся на телефоне
  P.clash = function (m) {
    const a = this.a, S = a.save, n = a.net, c = m.clash, row = (h, x) => `<div class="card cl2"><small>${h}</small><b>${esc(x.name || 'Без имени')}</b><span>Уровень ${x.lvl} · ${money(x.money)}</span><span>Машин: ${x.cars} · ID ${nid(x.num)}</span></div>`, lv = this.level;
    const w = this.win('Этот Google уже занят', `<div class="bd"><p class="note">Google ${esc(c.m || '')} привязан к другому аккаунту. Объединить их нельзя: деньги и покупки каждого остаются на своём месте.</p><div class="two cl3">${row('Сейчас открыт', { name: S.name, lvl: lv(S.xp), money: S.money, cars: S.cars.length, num: S.num })}${row('Привязан к Google', { ...c, lvl: lv(c.xp) })}</div><p class="note">Если войти во второй, нынешний аккаунт останется на этом телефоне: к нему можно вернуться в профиле.${S.login || S.google ? '' : ' Он гостевой, поэтому сначала лучше сохранить его логином.'}</p><div class="two" style="margin-top:12px"><button class="btn" data-k="no">Остаться</button><button class="btn a" data-k="go">Войти в «${esc(c.name || 'аккаунт')}»</button></div></div>`, 'n');
    this.tap(w, { '[data-k]': async b => { if (b.dataset.k === 'no') return this.close(); b.disabled = true; const r = await n.gate({ g: 'enter', auth: n.mk(), t: m.t }); if (r.ge) { this.close(); this.toast('Не получилось', r.ge); } } });
  };
  P.linkGoogle = async function (b) { if (b) b.disabled = true; const e = await this.a.net.google('link'); if (e) { if (b) b.disabled = false; this.toast('Google', e); } };
  P.gIcon = G; P.when = when;
}
