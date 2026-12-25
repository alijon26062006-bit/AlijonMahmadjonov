// Главный экран: меню, настройки, выход и регистрация. Сама 3D-сцена — в title-scene.js, город загружается после «Играть».
import { getProfile, saveProfile, getLife, getSettings, saveSettings, fullName, address } from './profile.js';

const $ = id => document.getElementById(id), root = $('title'), esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const CITIES = ['Душанбе', 'Худжанд', 'Бохтар', 'Куляб', 'Истаравшан', 'Турсунзаде', 'Вахдат', 'Гиссар', 'Пенджикент', 'Исфара', 'Канибадам', 'Нурек', 'Рогун', 'Хорог'];
const AREAS = ['Исмоили Сомони', 'Сино', 'Фирдавси', 'Шохмансур'];
const RECT = { x0: -8000, z0: -9000, w: 17000, h: 19000 }; // границы карты города, метры (data/index.json)
const LIMIT = { min: 6, max: 100 };
let stage = null, settings = getSettings(), soundOn = true; try { soundOn = localStorage.getItem('dd-sound') !== '0'; } catch { /* хранилище закрыто */ }

const enter = () => import('./app.js');
const skip = /[?&]dbg/.test(location.search) || window.claude?.hot?.data?.cam; // проверки игры и обновление страницы на ходу — сразу в город

if (skip) { root.remove(); enter(); } else { wire(); location.hash === '#ploshchadka' ? poly() : open(); }

async function open() {
  let done = 0; const step = () => { $('tLoad').firstElementChild.style.width = Math.min(100, ++done / 11 * 100) + '%'; };
  greet();
  try {
    const { createStage } = await import('./title-scene.js'); stage = await createStage($('stage'), { ...settings, step });
    stage.start(); requestAnimationFrame(() => requestAnimationFrame(() => root.classList.add('live')));
  } catch (e) { console.warn('сцена главного экрана', e); } // без 3D остаётся тот же кадр картинкой
  root.classList.add('ready');
  if (window.__dd) window.__dd.stage = stage;
  if (!getProfile()) setTimeout(() => register(), 1400);
}

const getMoney = () => { try { return JSON.parse(localStorage.getItem('dd-eco-1'))?.S.money; } catch { return null; } };
function greet() {
  const p = getProfile(), l = getLife(); if (!p) { $('who').textContent = 'Живи, работай и катайся по настоящему Душанбе'; return; }
  const a = address(); $('who').innerHTML = `<b>${esc(fullName(p))}</b>${a ? 'Дом: ' + esc(a) : ''}${l && !p.move ? `<br>День ${Math.floor(l.t / 1440) + 1}, ${(getMoney() ?? 0).toLocaleString('ru-RU')} сомони` : ''}`;
}

// ---------- лист сбоку ----------
let onClose = null;
function sheet(html, cls = '') { const s = $('sheet'); s.className = 'sheet open ' + cls; s.innerHTML = html; s.inert = false; $('front').inert = true; root.classList.add('busy'); return s; }
function closeSheet() { const s = $('sheet'); s.classList.remove('open'); s.inert = true; $('front').inert = false; root.classList.remove('busy'); stage?.go('menu'); greet(); onClose?.(); onClose = null; setTimeout(() => $('tPlay').focus({ preventScroll: true }), 60); }
addEventListener('keydown', e => { if (e.key === 'Escape' && $('sheet')?.classList.contains('open') && $('sheet').dataset.lock !== '1') closeSheet(); });

// ---------- регистрация ----------
function register(then) {
  const was = getProfile(), life = getLife(), [f, ...rest] = (life?.name || '').split(' ');
  const d = was ? structuredClone(was) : { first: f || '', last: rest.join(' '), age: '', city: 'Душанбе', area: '', home: null };
  $('sheet').dataset.lock = was ? '0' : '1'; stage?.go('form'); let moved = false;
  const steps = n => `<div class="steps" role="img" aria-label="Шаг ${n} из 3">${[1, 2, 3].map(i => `<i class="${i <= n ? 'on' : ''}"></i>`).join('')}</div>`;
  const foot = (n, go) => `<div class="foot">${n > 1 || was ? `<button class="back" type="button">${n > 1 ? 'Назад' : 'Отмена'}</button>` : ''}<button class="go" type="submit" form="reg">${go}</button></div>`;
  const back = (s, fn) => { const b = s.querySelector('.back'); if (b) b.onclick = fn; };
  const wrong = (input, text) => { const m = input.closest('.field').querySelector('small'); m.textContent = text; text ? input.setAttribute('aria-invalid', 'true') : input.removeAttribute('aria-invalid'); return !!text; };

  function one() {
    const s = sheet(`${steps(1)}<h3>Кто вы в этом городе?</h3><p class="sub">Так вас будут звать жители, и это имя будет в игровых документах.</p>
      <form class="body" id="reg" novalidate autocomplete="off"><div class="pair"><label class="field"><span>Имя</span><input id="rFirst" maxlength="20" value="${esc(d.first)}"><small role="alert"></small></label>
      <label class="field"><span>Фамилия</span><input id="rLast" maxlength="24" value="${esc(d.last)}"><small role="alert"></small></label></div>
      <label class="field short"><span>Возраст</span><input id="rAge" inputmode="numeric" maxlength="3" value="${esc(d.age)}"><small role="alert"></small></label></form>${foot(1, 'Дальше')}`);
    back(s, closeSheet); if (matchMedia('(pointer: fine)').matches) $('rFirst').focus({ preventScroll: true });
    $('reg').onsubmit = e => {
      e.preventDefault(); const name = v => v.trim().replace(/\s+/g, ' '); d.first = name($('rFirst').value); d.last = name($('rLast').value); const age = $('rAge').value.trim(), n = +age;
      const ok = /^[\p{L}][\p{L}\p{M}'’ʼ\- ]*$/u; const bad = [wrong($('rFirst'), !d.first ? 'Напишите имя' : ok.test(d.first) ? '' : 'Только буквы'), wrong($('rLast'), !d.last ? 'Напишите фамилию' : ok.test(d.last) ? '' : 'Только буквы'), wrong($('rAge'), !age ? 'Укажите возраст' : /^\d+$/.test(age) && n >= LIMIT.min && n <= LIMIT.max ? '' : `Число от ${LIMIT.min} до ${LIMIT.max}`)];
      if (bad.includes(true)) { s.querySelector('[aria-invalid]').focus(); return; } d.age = n; two();
    };
  }
  function two() {
    const s = sheet(`${steps(2)}<h3>Откуда вы?</h3><p class="sub">Город и район, где вы живёте. Точный адрес не нужен.</p>
      <form class="body" id="reg" novalidate autocomplete="off"><label class="field"><span>Город</span><input id="rCity" list="cities" maxlength="40" value="${esc(d.city)}"><datalist id="cities">${CITIES.map(c => `<option value="${c}">`).join('')}</datalist><small role="alert"></small></label>
      <div class="field" id="areaBox"></div></form>${foot(2, 'Дальше')}`);
    back(s, one);
    const area = () => {
      const home = $('rCity').value.trim().toLowerCase() === 'душанбе', b = $('areaBox'); if (b.dataset.k === String(home)) return; b.dataset.k = home; if (home && !AREAS.includes(d.area)) d.area = '';
      b.innerHTML = `<span id="aL">Район</span>` + (home ? `<div class="opts" role="group" aria-labelledby="aL">${AREAS.map(a => `<button type="button" aria-pressed="${a === d.area}">${a}</button>`).join('')}</div>` : `<input id="rArea" maxlength="40" aria-labelledby="aL" value="${esc(d.area)}">`) + '<small role="alert"></small>';
      for (const x of b.querySelectorAll('button')) x.onclick = () => { d.area = x.textContent; for (const y of b.querySelectorAll('button')) y.setAttribute('aria-pressed', y === x); b.querySelector('small').textContent = ''; };
    };
    area(); $('rCity').oninput = area;
    $('reg').onsubmit = e => {
      e.preventDefault(); d.city = $('rCity').value.trim(); if ($('rArea')) d.area = $('rArea').value.trim(); const noCity = wrong($('rCity'), d.city ? '' : 'Напишите город'); $('areaBox').querySelector('small').textContent = d.area ? '' : 'Укажите район';
      if (noCity) return $('rCity').focus(); if (!d.area) return ($('areaBox').querySelector('input,button')).focus(); three();
    };
  }
  async function three() {
    const s = sheet(`${steps(3)}<h3>Ваш дом в игровом Душанбе</h3><p class="sub">Найдите улицу или нажмите на карту. Здесь вы будете появляться, пока не переедете.</p>
      <form class="body" id="reg" novalidate autocomplete="off"><div class="pick"><div><label class="field"><span>Улица или место</span><input id="rFind" type="search" maxlength="40"></label><div id="found" aria-live="polite"></div>
      <label class="field house"><span id="hL">Дом, квартира</span><input id="rNo" maxlength="16" placeholder="Можно не указывать" value="${esc(d.home?.no || '')}"></label></div>
      <div id="cityMap" role="application" aria-label="Карта Душанбе: нажмите, чтобы выбрать дом"><img alt="" src="data/title/map.webp"><svg id="pin" viewBox="0 0 22 30" hidden><path d="M11 29C11 29 21 17.500 21 11A10 10 0 0 0 1 11C1 17.500 11 29 11 29Z"/><circle cx="11" cy="11" r="3.600" fill="#fff"/></svg><div class="zoom"><button type="button" aria-label="Ближе">+</button><button type="button" aria-label="Дальше">−</button></div></div></div></form>${foot(3, 'Поселиться здесь')}`, 'map');
    back(s, two); const go = s.querySelector('.go'); go.disabled = !d.home;
    const [streets, places] = await Promise.all(['data/streets.json', 'data/pois.json'].map(u => fetch(u).then(r => r.json()).catch(() => []))); if (!$('cityMap')) return;
    const near = (x, z) => { let b = 420, n = ''; for (const [k, p] of streets) for (let i = 0; i < p.length; i += 2) { const q = Math.hypot(p[i] - x, p[i + 1] - z); if (q < b) { b = q; n = k; } } return n; };
    const map = cityMap((x, z) => { $('rFind').value = ''; $('found').innerHTML = ''; choose(x, z, near(x, z) || 'Улица без названия'); });
    const choose = (x, z, label, fly) => { d.home = { x: Math.round(x), z: Math.round(z), label }; moved = true; go.disabled = false; map.pin(x, z, fly); $('hL').textContent = `${label}: дом, квартира`; };
    if (d.home) { map.pin(d.home.x, d.home.z, true); if (d.home.label) $('hL').textContent = `${d.home.label}: дом, квартира`; }
    const plain = t => t.toLowerCase().replace(/ӣ/g, 'и').replace(/ӯ/g, 'у').replace(/қ/g, 'к').replace(/ҳ/g, 'х').replace(/ҷ/g, 'дж').replace(/ғ/g, 'г').replace(/ё/g, 'е').replace(/й/g, 'и');
    const all = [...streets.map(([n, p]) => { let cx = 0, cz = 0, b = 1e9, at = [p[0], p[1]]; for (let i = 0; i < p.length; i += 2) { cx += p[i]; cz += p[i + 1]; } cx /= p.length / 2; cz /= p.length / 2; for (let i = 0; i < p.length; i += 2) { const q = Math.hypot(p[i] - cx, p[i + 1] - cz); if (q < b) { b = q; at = [p[i], p[i + 1]]; } } return { n, x: at[0], z: at[1], k: plain(n), t: 'улица', long: p.length }; }), ...places.map(p => ({ n: p.n, x: p.rx ?? p.x, z: p.rz ?? p.z, k: plain(p.n), t: 'рядом с этим местом' }))];
    $('rFind').oninput = () => {
      const w = plain($('rFind').value.trim()), out = $('found'); if (w.length < 2) { out.innerHTML = ''; return; }
      const hit = all.filter(a => a.k.includes(w)).sort((a, b) => (a.t !== b.t ? (a.t === 'улица' ? -1 : 1) : (b.long || 0) - (a.long || 0) || a.k.indexOf(w) - b.k.indexOf(w))).slice(0, 12);
      out.innerHTML = hit.length ? hit.map((h, i) => `<button type="button" data-i="${i}">${esc(h.n)}<small>${h.t}</small></button>`).join('') : '<p>Не нашлось. Попробуйте часть названия или выберите место на карте.</p>';
      for (const b of out.querySelectorAll('button')) b.onclick = () => { const h = hit[b.dataset.i]; choose(h.x, h.z, h.n, true); out.innerHTML = ''; $('rFind').value = h.n; };
    };
    $('rFind').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('found').querySelector('button')?.click(); } };
    $('reg').onsubmit = e => {
      e.preventDefault(); if (!d.home) return; d.home.no = $('rNo').value.trim();
      const kept = saveProfile({ ...d, move: moved || !!was?.move || !was }); closeSheet(); if (!kept) $('who').insertAdjacentHTML('beforeend', '<br>Браузер не даёт сохранить профиль: он пропадёт, когда вы закроете игру.'); then?.();
    };
  }
  one();
}

function cityMap(tap) { // карта: тянуть, щипок или колесо — масштаб, касание — выбрать
  const box = $('cityMap'), img = box.querySelector('img'), pin = $('pin'); let k = 1, x = 0, y = 0, min = 1, at = null; const P = new Map(); let moved = 0, gap = 0;
  const W = 1000, H = W * RECT.h / RECT.w; img.style.width = W + 'px'; img.style.height = H + 'px';
  const clampTo = () => { const w = box.clientWidth, h = box.clientHeight; min = Math.max(w / W, h / H); k = Math.min(Math.max(k, min), min * 14); x = Math.min(0, Math.max(w - W * k, x)); y = Math.min(0, Math.max(h - H * k, y)); };
  const paint = () => { clampTo(); img.style.transform = `translate(${x}px,${y}px) scale(${k})`; pin.toggleAttribute('hidden', !at); if (at) pin.style.transform = `translate(${x + at[0] * k}px,${y + at[1] * k}px)`; };
  const zoom = (f, cx = box.clientWidth / 2, cy = box.clientHeight / 2) => { const n = Math.min(Math.max(k * f, min), min * 14), r = n / k; x = cx - (cx - x) * r; y = cy - (cy - y) * r; k = n; paint(); };
  const view = (px, pz, s) => { k = min * s; x = box.clientWidth / 2 - px * k; y = box.clientHeight / 2 - pz * k; paint(); }, toMap = (wx, wz) => [(wx - RECT.x0) / RECT.w * W, (wz - RECT.z0) / RECT.h * H];
  const local = e => { const b = box.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  box.onpointerdown = e => { if (e.target.closest('button')) return; box.setPointerCapture(e.pointerId); P.set(e.pointerId, local(e)); if (P.size === 1) moved = 0; gap = 0; };
  box.onpointermove = e => { const a = P.get(e.pointerId); if (!a) return; const b = local(e); if (P.size === 1) { x += b[0] - a[0]; y += b[1] - a[1]; moved += Math.hypot(b[0] - a[0], b[1] - a[1]); P.set(e.pointerId, b); paint(); } else { P.set(e.pointerId, b); const [p, q] = [...P.values()], g = Math.hypot(p[0] - q[0], p[1] - q[1]); if (gap) zoom(g / gap, (p[0] + q[0]) / 2, (p[1] + q[1]) / 2); gap = g; moved = 99; } };
  box.onpointerup = e => { const one = P.size === 1; if (!P.delete(e.pointerId)) return; gap = 0; if (one && moved < 8) { const [cx, cy] = local(e); tap(RECT.x0 + (cx - x) / k / W * RECT.w, RECT.z0 + (cy - y) / k / H * RECT.h); } }; box.onpointercancel = e => { P.delete(e.pointerId); gap = 0; };
  box.addEventListener('wheel', e => { e.preventDefault(); const [cx, cy] = local(e); zoom(Math.exp(-e.deltaY * 0.0016), cx, cy); }, { passive: false });
  const [zi, zo] = box.querySelectorAll('.zoom button'); zi.onclick = () => zoom(1.7); zo.onclick = () => zoom(1 / 1.7);
  new ResizeObserver(paint).observe(box); clampTo(); view(...toMap(500, -200), 2.6);
  return { pin(wx, wz, fly) { at = toMap(wx, wz); fly ? view(...at, Math.max(k / min, 5)) : paint(); } };
}

// ---------- кнопки меню ----------
function wire() {
$('tSet').onclick = () => {
  stage?.go('form');
  const group = (id, list, now) => `<div class="opts" id="${id}" role="group">${list.map(([v, n]) => `<button type="button" data-v="${v}" aria-pressed="${v === now}">${n}</button>`).join('')}</div>`, p = getProfile();
  $('sheet').dataset.lock = '0';
  const s = sheet(`<h3>Настройки</h3><div class="body">
    <div class="row"><span><b>Графика</b><small>Авто: по скорости телефона</small></span>${group('sG', [['auto', 'Авто'], ['high', 'Высокая'], ['low', 'Низкая']], settings.gfx)}</div>
    <div class="row"><b>Звук</b>${group('sS', [['1', 'Включён'], ['0', 'Выключен']], soundOn ? '1' : '0')}</div>
    <div class="row"><b>Движение камеры</b>${group('sM', [['1', 'Включено'], ['0', 'Выключено']], settings.motion ? '1' : '0')}</div>
    <div class="row"><span><b>Профиль</b><small>${p ? esc(fullName(p)) + (address() ? ', ' + esc(address()) : '') : 'Ещё не создан'}</small></span><button class="back" type="button" id="sP">${p ? 'Изменить' : 'Создать'}</button></div>
    <p class="thin">Профиль хранится только на этом устройстве.<br>Спорткар: <a href="https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/CarConcept" target="_blank" rel="noopener">Car Concept</a>, Eric Chadwick, Darmstadt Graphics Group, лицензия <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a>; изменён: убраны знаки, поставлен игровой номер, модель упрощена. Герой: Microsoft Rocketbox (MIT). Город за окном: © OpenStreetMap contributors, Overture Maps; горы: Copernicus DEM.</p>
  </div><div class="foot"><button class="go" type="button">Готово</button></div>`);
  const on = (id, fn) => { for (const b of $(id).children) b.onclick = () => { for (const c of $(id).children) c.setAttribute('aria-pressed', c === b); fn(b.dataset.v); saveSettings(settings); }; };
  on('sG', v => { settings.gfx = v; stage?.setGfx(v); }); on('sM', v => { settings.motion = v === '1'; stage?.setMotion(settings.motion); });
  on('sS', v => { soundOn = v === '1'; try { localStorage.setItem('dd-sound', v); } catch { /* хранилище закрыто */ } });
  s.querySelector('.go').onclick = closeSheet; $('sP').onclick = () => register(); s.querySelector('.go').focus({ preventScroll: true });
};

$('tExit').onclick = () => { // в Telegram закрываем мини-приложение; вкладку, открытую человеком, браузер закрыть не даёт — говорим об этом
  const tg = window.Telegram?.WebApp; if (tg?.initData) return tg.close(); window.close();
  setTimeout(() => { $('bye').hidden = false; $('front').inert = true; $('byeBack').focus(); }, 120);
};
$('byeBack').onclick = () => { $('bye').hidden = true; $('front').inert = false; $('tExit').focus(); };

$('tPoly').onclick = poly;
$('tPlay').onclick = () => { if (!getProfile()) return register(play); play(); };
}
async function poly() { // тестовая сцена: гараж выключаем, чтобы не держать в памяти две сцены
  if (play.on) return; play.on = true; const box = $('poly'); box.hidden = false; stage?.dispose(); stage = null; root.classList.remove('live');
  const back = () => { box.hidden = true; play.on = false; try { history.replaceState(null, '', location.pathname + location.search); } catch { /* адрес менять нельзя */ } root.classList.remove('ready'); open(); };
  try { const { startPoly } = await import('./poly/scene.js'), api = await startPoly(box, { gfx: settings.gfx, onExit: back }); if (window.__dd) window.__dd.poly = api; }
  catch (e) { console.error('испытательная площадка', e); box.innerHTML = ''; back(); $('tNote').textContent = 'Площадка не открылась. Попробуйте ещё раз.'; }
}
async function play() {
  if (play.on) return; play.on = true; root.classList.add('busy'); $('front').inert = true;
  const { createSound } = await import('./sound.js'), sound = createSound(); try { sound.start(); } catch { /* без звука */ }
  if (matchMedia('(pointer: coarse)').matches) document.documentElement.requestFullscreen?.().then(() => screen.orientation?.lock?.('landscape')).catch(() => { /* где нельзя — игра попросит повернуть телефон */ });
  stage?.go('go', 2.1); stage?.ignite(); let v = 0; const rev = setInterval(() => { v = v < 7 ? v + 0.9 : 1.5; sound.update(0.06, true, v, v > 2, 0, 0); }, 60);
  setTimeout(() => {
    clearInterval(rev); sound.stop?.(); root.classList.add('out'); window.__ddEnter = true; enter();
    setTimeout(() => { stage?.dispose(); stage = null; root.remove(); }, 750);
  }, stage && settings.motion ? 1900 : 250);
}
