// node tools/qc_motor.js — локально, без аккаунта и сервера.
const { chromium } = require('playwright');
const path = require('node:path');
const fs = require('node:fs');
const root = path.resolve(__dirname, '../web');

async function check() {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      const file = path.resolve(root, '.' + url.pathname);
      if (url.origin !== 'http://localhost' || !file.startsWith(root + path.sep)) return route.abort();
      return route.fulfill({ path: file });
    });
    const imports = fs.readFileSync(path.join(root, 'index.html'), 'utf8').match(/<script type="importmap">.*?<\/script>/)[0];
    await page.route('http://localhost/', r => r.fulfill({ contentType: 'text/html',
      body: imports + '<canvas></canvas><button>Газ</button>' }));
    await page.goto('http://localhost/');
    const results = await page.evaluate(async () => {
      const { Drive } = await import('./src/drive.js');
      const { SIZE, carModel, CarView } = await import('./src/cars.js');
      const { Input } = await import('./src/input.js');
      const { Sound } = await import('./src/sound.js');
      const assert = (value, msg) => { if (!value) throw new Error(msg); };
      const world = { around() {}, surf: () => 0, ground: () => 0, normal: (x, z, n) => n.set(0, 1, 0) };
      // Файл из Blender должен работать с теми же осями и деталями, что и остальные машины.
      const model = await carModel('cls63');
      assert(model.mid && model.low && model.wl, 'уровни детализации CLS');
      const cls = new CarView('cls63', model, '#111317', '1234AB01');
      for (const k of ['dl', 'dr', 'rdl', 'rdr', 'hood', 'trunk']) {
        assert(cls.has(k), 'нет детали ' + k);
        cls.open(k, 1);
        cls.move(1);
        assert(cls.part[k].v === 1 && cls.part[k].g.quaternion.w < 1, 'не открывается ' + k);
      }
      const driver = new Drive(SIZE.cls63, world);
      driver.spin = 1; driver.sw = .25; driver.pose(cls);
      assert(cls.wheels.length === 4 && cls.part.steer.g.quaternion.w < 1, 'руль или колёса CLS');
      for (const { hub, spin } of cls.wheels) {
        assert(Math.abs(hub.position.y * spin.rotation.x + SIZE.cls63.r) < .0001, 'ход колеса CLS');
      }
      cls.dispose();
      const input = new Input({ canvas: document.querySelector('canvas') });
      const button = document.querySelector('button');
      input.hold(button, 'gas');
      const press = (event, code = 'KeyW') => document.body.dispatchEvent(new KeyboardEvent(event, { code, bubbles: true }));
      const touch = event => button.dispatchEvent(new PointerEvent(event, { pointerId: 4, pointerType: 'touch' }));
      const dt = 1 / 60, rows = [];
      const context = new OfflineAudioContext(1, 44100 * 12, 44100);
      window.AudioContext = class { constructor() { return context; } };
      const sound = new Sound({ sfx: 1, music: 0 });
      sound.start();
      // Планируем на шкале времени офлайн-контекста те же изменения, что при езде.
      let now = 0;
      sound.to = (param, value, tau = .06) => param.setTargetAtTime(value, now, tau);
      for (const id of ['w124','w212','w222','g463','cls63']) {
        const d = new Drive(SIZE[id], world), box = d.box;
        let time100, before, gear, shifts = 0;
        const step = () => d.update(dt, input.read(dt));
        touch('pointerdown');
        for (let i = 0; i < 60; i++) step();
        const speed = d.kmh;
        touch('pointercancel');
        assert(!input.read(dt).gas && speed > 1, id + ' педаль');
        d.reset(0, 0, 0);
        for (let i = 0; i < 1200; i++) {
          if (i === 30) press('keydown');
          step();
          if (i === 89) assert(Math.abs(d.kmh - speed) < .01, id + ' W');
          if (id === 'w212' && i < 660) {
            now = i * dt;
            sound.car(d, input.o, false, false, false);
          }
          if (d.kmh >= 100 && !time100) time100 = i * dt - .5;
          if (box.ev.splice(0).includes('up')) {
            before = box.n; gear = box.gear; shifts++;
          }
          if (before && !box.sh) {
            assert(box.n < before && box.gear === gear, id + ' сброс оборотов');
            before = 0;
          }
          assert(Number.isFinite(d.speed + box.n) && box.n <= box.G.red * 1.05, id + ' обороты');
        }
        assert(shifts >= 2 && time100 > 0 && d.kmh <= SIZE[id].top + 1, id + ' разгон');
        press('keyup');
        const top = d.kmh;
        for (let i = 0; i < 180; i++) step();
        assert(d.kmh < top && !box.load, id + ' накат');
        press('keydown', 'KeyS');
        for (let i = 0; i < 600; i++) step();
        assert(d.kmh < 1 && !d.rev, id + ' остановка');
        press('keyup', 'KeyS'); step(); press('keydown', 'KeyS');
        for (let i = 0; i < 80; i++) step();
        assert(d.fwd < 0 && box.gear === -1, id + ' задний ход');
        press('keyup', 'KeyS');
        // Лёгкий газ, затем кикдаун с высокой ступени на 70 км/ч.
        d.reset(0, 0, 0);
        box.gear = box.G.g.length;
        const rpm = 70 / 3.6 / d.spec.r * 30 / Math.PI;
        box.n = rpm * box.ratio();
        for (let i = 0; i < 120; i++) box.step(dt, 70 / 3.6, 1, 0, 0, 0, 1, 0);
        assert(box.ev.length === 1, id + ' задержка кикдауна');
        assert(box.gear < box.G.g.length && box.n < box.G.red && box.n > box.G.red * .48, id + ' кикдаун');
        assert(box.ev.includes('down') && !box.ev.includes('up'), id + ' лишнее переключение');
        box.reset(2);
        box.want(1, 2, 0, 0);
        assert(!box.gear && box.ev.includes('grind'), id + ' сцепление');
        box.want(1, 2, 1, 0);
        assert(box.gear === 1, id + ' ручная передача');
        rows.push({ id, time100, shifts, kmhAt19_5s: top });
      }
      for (const id of ['tesla', 'vaz2106', 'x5']) {
        const d = new Drive(SIZE[id], world);
        for (let i = 0; i < 300; i++) d.update(dt, { ...input.o, gas: 1, brake: 0 });
        assert(d.kmh > 10 && Number.isFinite(d.box.n), id + ' стандартная коробка');
      }
      now = 11;
      sound.off();
      const samples = (await context.startRendering()).getChannelData(0);
      const rms = sec => Math.sqrt(samples.slice(sec * 44100, (sec + .2) * 44100)
        .reduce((a, x) => a + x * x, 0) / 8820);
      assert(rms(.2) > .001 && rms(2) > rms(.2) && rms(11.8) < .001, 'звук');
      return rows;
    });
    if (errors.length) throw new Error(errors.join('\n'));
    console.table(results);
  } finally { await browser.close(); }
}
check().catch(e => { console.error(e); process.exitCode = 1; });
