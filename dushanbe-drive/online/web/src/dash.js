// Салон вблизи: живые приборы и внутреннее зеркало. Создаётся один раз, когда игрок впервые смотрит из этой машины; снаружи не рисуется.
import * as T from 'three'; import { U, clamp } from './world.js'; import { GEAR } from './gear.js'; import { paintMat } from './cars.js';

// Цвета подсветки и компоновка приборов. Геометрия щитка в метрах, разметка шкал в общей системе 768 × 300.
const classic = { c: '#fff5dd', n: '#ff582c', rim: '#a99e8f', face: '#242823', radius: 37 };
const modern = { c: '#f5faff', n: '#ff3b21', rim: '#a8b2c1', face: '#1b2837', lcd: '#83cdf7', radius: 65 };
const LOOK = {
  vaz2106: { ...classic, left: true, rim: '#d0cfc5', n: '#f4e5bb', radius: 60 },
  vaz2107: { ...classic, left: true, rim: '#626159', c: '#e7f5db', radius: 23 },
  volga: { ...classic, center: true, rim: '#bfb7ab', c: '#fffae4', face: '#18211f' },
  corolla: { ...classic, c: '#d4f0e3', face: '#191e1e', rim: '#455053', radius: 16 },
  nexia: { ...classic, face: '#161c20', c: '#dceee7', rim: '#45494a', n: '#ff532b' },
  w124: { hood: 113, ...classic, center: true, rim: '#555b5d', n: '#ff9337', face: '#1c2023' },
  e34: { ...classic, left: true, c: '#ffb555', n: '#ff5222', rim: '#474948', face: '#201715' },
  w212: { hood: 113, ...modern, center: true, lcd: null, n: '#f76937', c: '#faffff' },
  passat: { hood: 113, ...modern, c: '#8cbcfc', face: '#1a2355', rim: '#9697a6', lcd: '#ff5841' },
  a4: { ...modern, c: '#f9eee9', face: '#211919', rim: '#adabaa', lcd: '#ff534b' },
  tucson: { ...modern, c: '#c0ebff', face: '#112847', rim: '#a3b6c3' },
  amarok: { ...modern, face: '#1c2125', lcd: '#dbeaff' },
  g463: { hood: 238, ...modern, left: true, lcd: '#fdfdfc', face: '#222429' },
  patrol: { hood: 238, ...modern, face: '#1a1c24', rim: '#c4c7cd', lcd: '#ff5d46' },
  rrs: { hood: 238, ...modern, left: true, rim: '#727e89', face: '#112335', lcd: '#8bd8f8' },
  w222: { ...modern, left: true, radius: 20, rim: '#848f9c', lcd: '#aae5ff' },
  cls63: { ...modern, amg: true, radius: 58 },
  x5: { hood: 238, ...modern, left: true, sport: true, lcd: '#7dcfff', rim: '#73838b' },
  tesla: { t: 1 }
};
// Точки установки относительно реальных щитков за рулём. Наклон идёт за плоскостью панели.
const fit = (w, x, y, z, tilt = -.18) => ({ w, p: [x, y, z], tilt });
export const FIT = {
  vaz2106: fit(.288, -.358, .963, -.802), vaz2107: fit(.29, -.358, .963, -.802),
  nexia: fit(.268, -.392, .952, -.61), volga: fit(.359, -.398, .95, -.779),
  corolla: fit(.21, -.327, .911, -.502), e34: fit(.265, -.368, .977, -.54),
  w124: fit(.241, -.359, .902, -.514, -.23), w212: fit(.248, -.359, .954, -.566, -.23),
  w222: fit(.302, -.328, .961, -.795), cls63: fit(.408, -.396, .958, -.526, 0),
  tucson: fit(.25, -.454, 1.127, -.531, -.32), amarok: fit(.229, -.448, 1.211, -.763, -.29),
  g463: fit(.226, -.402, 1.263, -.481, -.29), patrol: fit(.245, -.424, 1.253, -.659, -.26),
  x5: fit(.303, -.413, 1.095, -.623, -.31), rrs: fit(.24, -.413, 1.18, -.581, -.28),
  a4: fit(.253, -.388, .909, -.55, -.27), passat: fit(.224, -.348, .937, -.553, -.21),
  tesla: fit(.391, 0, .868, -.701, -.358)
};
const pics = new Map(), _v = new T.Vector3(), _m = new T.Matrix4();
const A0 = 2.36, A1 = -2.36;
// Имена индексов неизменны при перестановке циферблатов. Первая стрелка — обороты, вторая — скорость.
function layout(l) {
  if (l.center) return [[649, 165, 93], [384, 150, 135], [119, 165, 93]];
  const pair = [[155, 150, 130], [613, 150, 130]];
  if (l.left) pair.reverse();
  if (!l.lcd) pair.push([384, 157, 65]);
  return pair;
}
export function face(max, red, k, l) {
  const c = document.createElement('canvas'); c.width = 768; c.height = 300;
  const g = c.getContext('2d');
  g.textAlign = 'center'; g.textBaseline = 'middle';
  const gradient = g.createLinearGradient(0, 0, 0, 300);
  gradient.addColorStop(0, '#0a0b0e'); gradient.addColorStop(.5, '#181b20'); gradient.addColorStop(1, '#06070a');
  g.fillStyle = gradient; g.beginPath(); g.roundRect(0, 0, 768, 300, l.radius || 36); g.fill();
  const label = (text, x, y, size, tint) => {
    g.fillStyle = tint; g.font = 'bold ' + size + 'px sans-serif'; g.fillText(text, x, y);
  };
  layout(l).forEach(([x, y, r], j) => {
    const fuel = j === 2, speed = j === 1;
    const n = [k, max, 1][j], divisions = speed ? max / 20 : fuel ? 4 : k;
    const sub = speed ? 2 : fuel ? 2 : 5;
    const face = g.createRadialGradient(x, y, r * .07, x, y, r);
    face.addColorStop(0, l.face || '#202328'); face.addColorStop(.75, '#0a0d11'); face.addColorStop(1, '#05060a');
    g.fillStyle = face; g.beginPath(); g.arc(x, y, r, 0, 2 * Math.PI); g.fill();
    const arc = (a, b, radius, width, tint) => {
      g.strokeStyle = tint; g.lineWidth = width; g.beginPath();
      g.arc(x, y, r * radius, -Math.PI / 2 - A0 + (A0 - A1) * a, -Math.PI / 2 - A0 + (A0 - A1) * b); g.stroke();
    };
    arc(0, 1, .95, 2, l.c);
    arc(0, 1, .77, 1.4, l.rim);
    if (!j) arc(red / n, 1, .88, r * .13, '#b01c12');
    if (fuel) arc(0, .15, .89, r * .14, '#c33017');
    if (l.sport && !fuel) arc(0, 1, .99, 5, j ? '#418cfa' : '#f23b21');
    for (let i = 0; i <= divisions * sub; ++i) {
      const t = i / (divisions * sub), major = i % sub === 0;
      const v = n * t, a = A0 + (A1 - A0) * t, u = -Math.sin(a), w = -Math.cos(a);
      const hot = !j && v >= red || fuel && t < .15;
      const len = major ? .76 : .87;
      g.strokeStyle = hot ? '#ffb190' : l.c;
      g.lineWidth = (major ? .043 : .019) * r;
      g.beginPath(); g.moveTo(x + u * r * .95, y + w * r * .95); g.lineTo(x + u * r * len, y + w * r * len); g.stroke();
      if (!major || speed && (i / sub) % 2 && max > 160 || fuel && i % 4) continue;
      const text = fuel ? ['E', '½', 'F'][i / 4] : Math.round(v);
      label(text, x + u * r * .595, y + w * r * .595, r * (fuel ? .27 : .183), hot ? '#ff7a56' : l.c);
    }
    if (fuel) {
      // Пистолет АЗС.
      const h = y + .47 * r;
      g.fillStyle = l.c; g.fillRect(x - 10, h - 10, 16, 21); g.fillRect(x - 13, h + 9, 22, 4);
      g.fillStyle = '#131619'; g.fillRect(x - 7, h - 7, 10, 7);
      g.beginPath(); g.moveTo(x + 5, h - 1); g.bezierCurveTo(x + 18, h - 3, x + 17, h + 17, x + 17, h - 3); g.lineTo(x + 12, h - 8);
      g.strokeStyle = l.c; g.lineWidth = 3; g.stroke();
    } else {
      label(speed ? 'km/h' : '×1000', x, y + r * .42, r * .16, l.c);
      if (l.amg && !speed) label('AMG', x, y + r * .67, r * .152, '#c6d1dd');
    }
    const sheen = g.createLinearGradient(x, y - r, x, y + r);
    sheen.addColorStop(0, '#b6dcff38'); sheen.addColorStop(.48, '#bfd8ff09'); sheen.addColorStop(.5, '#acd6ff00');
    g.fillStyle = sheen; g.beginPath(); g.arc(x, y, r, 0, 2 * Math.PI); g.fill();
  });
  const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 4; return t;
}

// Один буфер для козырька, посадочных колец и металлических осей всех стрелок.
function surround(u, l, dials) {
  const pos = [], colors = [], ix = [], color = new T.Color();
  function band(x, y, w, h, radius, profile) {
    let prev;
    for (const [dr, z, tint, shine] of profile) {
      const start = pos.length / 3, circle = w === radius, count = circle ? 40 : 44;
      if (dr === -radius && circle) {
        pos.push((x - 384) * u, (150 - y) * u, z);
        color.set(tint); colors.push(color.r, color.g, color.b);
        for (let i = 0; i < count; ++i) ix.push(prev + i, prev + (i + 1) % count, start);
        break;
      }
      for (let i = 0; i < 4; ++i) {
        for (let k = 0; k < (circle ? 10 : 11); ++k) {
          const a = Math.PI / 2 * (i + k / 10), s = Math.sin(a), c = Math.cos(a);
          const px = x - 384 + (i === 0 || i === 3 ? 1 : -1) * (w - radius) + c * (radius + dr);
          const py = 150 - y + (i < 2 ? 1 : -1) * (h - radius) + s * (radius + dr);
          pos.push(px * u, py * u, z);
          const v = shine ? .25 + .64 * s * s + .23 * Math.pow(Math.max(0, Math.sin(a * 4 + .5)), 4) : .83 + .17 * s;
          color.set(tint).multiplyScalar(v);
          colors.push(color.r, color.g, color.b);
        }
      }
      if (prev !== undefined) {
        for (let i = 0; i < count; ++i) {
          const j = (i + 1) % count;
          ix.push(prev + i, prev + j, start + i, start + i, prev + j, start + j);
        }
      }
      prev = start;
    }
  }
  band(384, 150, 384, 150, l.radius, [[7, -.047, '#14161a'], [13, -.004, '#323439'], [9, .002, '#4b5056'], [0, .003, '#121417'], [-2, -.001, '#080b0d']]);
  if (l.hood) {
    const hood = (x, y, z) => {
      pos.push(x * u, y * u, z); colors.push(.006, .009, .012);
      return pos.length / 3 - 1;
    };
    for (let i = 0; i <= 20; ++i) {
      const t = (i - 10) / 10;
      const x = t * (l.hood > 200 ? 610 : 566);
      hood(x, -136, -.004);
      const j = hood(x, 142 + l.hood * (1 - Math.pow(t, 4)), -.004);
      if (i) ix.push(j - 3, j - 2, j, j, j - 1, j - 3);
    }
  }
  for (const [x, y, r] of dials) {
    band(x, y, r, r, r, [[9, -.001, '#090b0c'], [7, .003, l.rim, 1], [3, .004, '#dde4ed', 1], [0, .004, l.rim, 1], [-1, 0, '#15181c']]);
    band(x, y, 12, 12, 12, [[1, .003, l.rim, 1], [-1, .005, '#676f7a'], [-3, .006, '#15171c'], [-12, .007, '#36383e']]);
  }
  const geom = new T.BufferGeometry();
  geom.setAttribute('position', new T.Float32BufferAttribute(pos, 3));
  geom.setAttribute('color', new T.Float32BufferAttribute(colors, 3)); geom.setIndex(ix); return geom;
}
const hand = (len, w) => { const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute([-w, -len * .2, 0, w, -len * .2, 0, w * .35, len, 0, -w * .35, len, 0], 3)); g.setIndex([0, 1, 2, 0, 2, 3]); return g; };

// У дисплея между циферблатами меняется только маленькая текстура цифр.
function lcd(g, u, mat, l) {
  const canvas = document.createElement('canvas'); canvas.width = 168; canvas.height = 232;
  const ctx = canvas.getContext('2d'), map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  const screen = new T.Mesh(new T.PlaneGeometry(canvas.width * u, canvas.height * u), mat({ map }));
  screen.position.z = .003; g.add(screen);
  let lastSpeed, lastGear, lastFuel;
  return {
    map,
    update(D, fuel) {
      const speed = Math.round(Math.abs(D.kmh)), gear = D.box.gear, tank = Math.round(clamp(fuel ?? 1, 0, 1) * 100);
      const mode = gear < 0 ? 'R' : !gear ? 'N' : (D.gm ? 'M' : 'D') + gear;
      if (lastSpeed === speed && lastGear === mode && lastFuel === tank) return;
      lastSpeed = speed; lastGear = mode; lastFuel = tank;
      ctx.fillStyle = '#0b1016'; ctx.fillRect(0, 0, 168, 232);
      ctx.textAlign = 'center'; ctx.fillStyle = '#f3f9ff'; ctx.font = 'bold 82px sans-serif';
      ctx.fillText(speed, 84, 82, 160);
      ctx.fillStyle = l.lcd; ctx.font = 'bold 30px sans-serif'; ctx.fillText('км/ч', 84, 118);
      ctx.fillStyle = l.lcd; ctx.font = 'bold 56px sans-serif'; ctx.fillText(mode, 84, 184);
      ctx.fillStyle = '#3d4d55'; ctx.fillRect(10, 204, 148, 12);
      ctx.fillStyle = tank <= 12 ? '#ff852d' : '#e6eff9'; ctx.fillRect(10, 204, 1.48 * tank, 12);
      map.needsUpdate = true;
    }
  };
}

// Центральный экран Model 3. Величины и ночная тема меняются независимо от циферблатов других машин.
function evScreen(g, speed, mode, charge, dark) {
  const ink = dark ? '#ecf3f7' : '#111d2a', gray = dark ? '#a1b4c5' : '#526273';
  g.fillStyle = dark ? '#131b24' : '#f8fafd'; g.fillRect(0, 0, 512, 256);
  g.textAlign = 'left'; g.font = 'bold 25px sans-serif';
  ['P', 'R', 'N', 'D'].forEach((letter, i) => {
    g.fillStyle = mode === letter ? ink : gray; g.fillText(letter, 24 + i * 38, 39);
    if (mode === letter) { g.fillStyle = '#2588ef'; g.fillRect(22 + i * 38, 46, 22, 4); }
  });
  g.font = 'bold 114px sans-serif'; g.fillStyle = ink; g.fillText(speed, 20, 163, 178);
  g.fillStyle = gray; g.font = 'bold 25px sans-serif'; g.fillText('км/ч', 28, 202);
  g.fillStyle = dark ? '#202d3b' : '#e3eaf1'; g.fillRect(218, 0, 294, 256);
  g.fillStyle = gray; g.font = 'bold 23px sans-serif'; g.textAlign = 'right'; g.fillText(charge + '%', 478, 38);
  g.fillRect(304, 20, 88, 19); g.fillRect(392, 25, 4, 9);
  g.fillStyle = charge <= 12 ? '#f07c24' : '#21af76'; g.fillRect(307, 23, charge * .82, 13);
  g.strokeStyle = dark ? '#617387' : '#a6bdce'; g.lineWidth = 5;
  g.beginPath(); g.moveTo(255, 242); g.lineTo(337, 73); g.moveTo(475, 242); g.lineTo(393, 73); g.stroke();
  // Машина в перспективе на полосе движения.
  g.fillStyle = '#326db8'; g.beginPath(); g.roundRect(324, 137, 82, 77, 17); g.fill();
  g.fillStyle = '#76b2e4'; g.beginPath(); g.roundRect(330, 137, 70, 53, 15); g.fill();
  g.fillStyle = '#263743'; g.beginPath(); g.roundRect(335, 148, 60, 30, 9); g.fill();
  g.fillStyle = '#f54440'; g.fillRect(329, 190, 19, 6); g.fillRect(382, 190, 19, 6);
}

// Координаты стекла в центральной консоли каждой модели. По глубине до пластика 3 мм.
// W124 и Passat получают небольшой бортовой компьютер, остальные — местную карту и скорость.
const MEDIA = {
  w124:   [-.012, .907, -.671, .143, '#ffc36b', true],
  passat: [-.012, .946, -.711, .139, '#ff6c55', true],
  w212:   [-.012, .957, -.731, .143, '#9acbff'],
  g463:   [-.013, 1.287, -.631, .159, '#bde5ff'],
  patrol: [-.014, 1.277, -.811, .168, '#ff5544'],
  rrs:    [-.014, 1.206, -.731, .164, '#5fe8da'],
  x5:     [-.014, 1.136, -.731, .164, '#54aaff']
};

// Рисуем только один фрагмент карты при смене города или выезде за его пределы.
// Texture обновляется не чаще пяти раз в секунду, без дополнительных рендеров WebGL.
function roadTile(D, tile) {
  const map = D.w?.map;
  if (!map?.edges?.length) return null;
  if (tile?.map === map && Math.abs(tile.x - D.x) < 180 && Math.abs(tile.z - D.z) < 180) return tile;
  const image = tile?.image || document.createElement('canvas');
  image.width = image.height = 512;
  const g = image.getContext('2d');
  g.fillStyle = '#192b40'; g.fillRect(0, 0, 512, 512);
  g.translate(256, 256); g.scale(.5, .5); g.translate(-D.x, -D.z);
  g.lineCap = 'round'; g.lineJoin = 'round';
  for (const e of map.edges) {
    const p = e[6];
    let found = false;
    for (let i = 2; i < p.length; i += 2) {
      const x = p[i - 2], z = p[i - 1], x1 = p[i], z1 = p[i + 1];
      if (Math.min(x, x1) > D.x + 512 || Math.max(x, x1) < D.x - 512 ||
          Math.min(z, z1) > D.z + 512 || Math.max(z, z1) < D.z - 512) continue;
      if (!found) { g.beginPath(); found = true; }
      g.moveTo(x, z); g.lineTo(x1, z1);
    }
    if (!found) continue;
    g.strokeStyle = e[2] <= 2 ? '#bed7e5' : '#61829c';
    g.lineWidth = Math.max(6, e[3]); g.stroke();
  }
  return { map, x: D.x, z: D.z, image };
}

function mediaPanel(group, mat, [x, y, z, w, accent, classicPanel]) {
  const c = document.createElement('canvas'); c.width = 320; c.height = 160;
  const g = c.getContext('2d'), tex = new T.CanvasTexture(c);
  tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 2;
  const panel = new T.Mesh(new T.PlaneGeometry(w, .077), mat({ map: tex }));
  panel.position.set(x, y, z).sub(group.position).applyAxisAngle(new T.Vector3(1, 0, 0), -group.rotation.x);
  panel.rotation.x = -group.rotation.x; group.add(panel);
  let cooldown = 0, tile, last;
  return {
    tex,
    update(D, dt) {
      cooldown -= dt;
      if (cooldown > 0) return;
      cooldown = .2;
      const speed = Math.round(Math.abs(D.kmh || 0)), gear = D.box.gear;
      if (!classicPanel) {
        const next = roadTile(D, tile);
        if (tile !== next) last = undefined;
        tile = next;
      }
      const trip = ((D.travel || 0) / 1000).toFixed(1);
      const key = tile ? [speed, Math.round(D.x), Math.round(D.z), Math.round(D.yaw * 45)].join('/') : [speed, gear, trip].join('/');
      if (last === key) return;
      last = key;
      tex.needsUpdate = true;
      g.fillStyle = '#091019'; g.fillRect(0, 0, 320, 160);
      g.textAlign = 'center'; g.fillStyle = classicPanel ? accent : '#f0f8ff';
      g.font = 'bold 82px sans-serif'; g.fillText(speed, 80, 95, 134);
      g.font = 'bold 27px sans-serif'; g.fillStyle = accent; g.fillText('км/ч', 80, 133);
      if (tile) {
        g.save(); g.beginPath(); g.rect(156, 0, 164, 160); g.clip();
        g.translate(238, 92); g.rotate(D.yaw);
        g.drawImage(tile.image, (tile.x - D.x) * .5 - 256, (tile.z - D.z) * .5 - 256);
        g.restore();
        g.beginPath(); g.moveTo(238, 62); g.lineTo(262, 111); g.lineTo(238, 102); g.lineTo(214, 111); g.closePath();
        g.strokeStyle = '#082038'; g.lineWidth = 7; g.stroke(); g.fillStyle = accent; g.fill();
      } else {
        g.fillRect(157, 22, 3, 116);
        g.font = 'bold 52px monospace';
        g.fillText(gear < 0 ? 'R' : !gear ? 'N' : (D.gm ? 'M' : 'D') + gear, 240, 76);
        g.font = 'bold 26px monospace'; g.fillText(trip + ' км', 240, 125, 136);
      }
    }
  };
}

class Dash {
  constructor(cv, spec) { const l = this.l = LOOK[cv.id] || modern, s = spec, G = GEAR[cv.id], f = this.f = FIT[cv.id] || {}, g = this.g = new T.Group(), W = this.w = f.w || .3, H = W * 300 / 768; this.mats = []; const mat = o => { const m = new T.MeshBasicMaterial({ fog: false, ...o }); m.userData.c = m.color.clone(); this.mats.push(m); return m; }; this.max = Math.ceil(((s.top || 180) + 15) / 20) * 20; this.k = G ? Math.ceil((G.red + 600) / 1000) : 7; this.red = G ? G.red : 6000;
    if (l.amg) { this.max = 320; this.k = 8; }
    if (l.t) { const c = this.cn = document.createElement('canvas'); c.width = 512; c.height = 256; this.cx = c.getContext('2d'); this.tx = new T.CanvasTexture(c); this.tx.colorSpace = T.SRGBColorSpace; g.add(new T.Mesh(new T.PlaneGeometry(W, .188), mat({ map: this.tx }))); }
    else { const key = cv.id + '/' + this.max; if (!pics.has(key)) pics.set(key, face(this.max, this.red / 1000, this.k, l)); g.add(new T.Mesh(new T.PlaneGeometry(W, H), mat({ map: pics.get(key), alphaTest: .5 }))); const u = W / 768, m = mat({ color: l.n }), put = (x, y, r) => { const o = new T.Mesh(hand(r * u, 5 * u * (r > 60 ? 1 : .7)), m); o.position.set((x - 384) * u, (150 - y) * u, .0025); g.add(o); return o; }; const dials = layout(l);
      if (l.lcd) this.lcd = lcd(g, u, mat, l);
      this.n = dials.map(([x, y, r]) => put(x, y, r * .88));
      g.add(new T.Mesh(surround(u, l, dials), mat({ vertexColors: true, side: T.DoubleSide })));
    }
    if (cv.id === 'w222') {
      // Справа на текстуре исходного W222 повторяется спидометр. Здесь ставим экран бортового компьютера.
      const c = document.createElement('canvas'); c.width = 384; c.height = 128;
      this.info = new T.CanvasTexture(c); this.info.colorSpace = T.SRGBColorSpace;
      const display = new T.Mesh(new T.PlaneGeometry(.317, .106), mat({ map: this.info }));
      display.position.set(.312, .012, -.023); display.rotation.x = -.358 - f.tilt; g.add(display);
    }
    g.position.set(...f.p); g.rotation.x = f.tilt; cv.body.add(g); this.a = [0, 0, 0];
    if (MEDIA[cv.id]) this.media = mediaPanel(g, mat, MEDIA[cv.id]);
  }
  tick(D, fuel, dt) { const n = U.uNight.value, b = .72 + .28 * n; for (const m of this.mats) m.color.copy(m.userData.c).multiplyScalar(b); const v = Math.abs(D.kmh || 0);
    if (this.l.t) {
      const speed = Math.round(v), mode = D.rev || D.box.gear < 0 ? 'R' : D.speed < .2 && D.bh ? 'P' : D.box.gear === 0 ? 'N' : 'D';
      const charge = Math.round(clamp(fuel ?? 1, 0, 1) * 100), dark = n > .55;
      if (this.lastV === speed && this.lastM === mode && this.lastC === charge && this.dark === dark) return;
      this.lastV = speed; this.lastM = mode; this.lastC = charge; this.dark = dark;
      evScreen(this.cx, speed, mode, charge, dark); this.tx.needsUpdate = true; return;
    }
    this.media?.update(D, dt);
    if (this.lcd) this.lcd.update(D, fuel);
    if (this.info) {
      const tank = Math.round(clamp(fuel ?? 1, 0, 1) * 100);
      if (tank !== this.tank) {
        this.tank = tank;
        const g = this.info.image.getContext('2d');
        g.fillStyle = '#090e14'; g.fillRect(0, 0, 384, 128);
        g.fillStyle = '#b9dff5'; g.font = 'bold 25px sans-serif'; g.fillText('S 500', 23, 41);
        g.font = '22px sans-serif'; g.fillText('Топливо', 23, 82);
        g.fillStyle = tank <= 12 ? '#ff8229' : '#eef8ff'; g.font = 'bold 45px sans-serif';
        g.fillText(tank + '%', 230, 78);
        g.fillStyle = '#26394c'; g.fillRect(23, 98, 338, 9);
        g.fillStyle = tank <= 12 ? '#ff8229' : '#72c1ed'; g.fillRect(23, 98, 3.38 * tank, 9);
        this.info.needsUpdate = true;
      }
    }
    const rpm = (D.rpm || 0) * this.red / 1000 / this.k;
    for (let i = 0; i < this.n.length; i++) {
      const target = i === 0 ? rpm : i === 1 ? v / this.max : fuel ?? 1;
      this.a[i] += (clamp(target, 0, 1) - this.a[i]) * Math.min(1, dt * (i === 0 ? 12 : i === 1 ? 9 : 2));
      this.n[i].rotation.z = A0 + (A1 - A0) * this.a[i];
    }
  }
  dispose() {
    this.g.removeFromParent();
    for (const geometry of new Set(this.g.children.map(o => o.geometry))) geometry.dispose();
    for (const m of this.mats) m.dispose();
    this.lcd?.map.dispose(); this.tx?.dispose(); this.info?.dispose(); this.media?.tex.dispose(); // общие текстуры шкал остаются в pics
  }
}
// зеркало под крышей, если у модели его нет: корпус и стекло, в которое смотрит камера зеркал
function rear(cv, s) { if (cv.mir.some(q => q[0] === 12) || !s.sw) return; cv.root.updateMatrixWorld(true); const M = cv.body.matrixWorld, I = _m.copy(M).invert(), R = new T.Raycaster(), e = s.eye || [-.37, 1.1, .1], f = FIT[cv.id] || {}; let y = f.my, z = f.mz; const gl = cv.shell.find(o => o.material === cv.gm); if (y === undefined && gl) for (y = s.h - .12; y > e[1] - .05; y -= .02) { const a = new T.Vector3(.02, y, e[2]).applyMatrix4(M); R.set(a, new T.Vector3(0, 0, -1).transformDirection(M)); R.far = 2; const h = R.intersectObjects([gl, cv.shell[0]], false)[0]; if (h && h.object === gl) { z = _v.copy(h.point).applyMatrix4(I).z + .11; y -= .035; break; } } if (z === undefined) return;
  const P = [], N = [], C = [], A = [], B = [], ix = [], box = (w, h, d, zc, c, r, id) => { const g = new T.BoxGeometry(w, h, d), o = P.length / 3, p = g.attributes.position, n = g.attributes.normal; for (let i = 0; i < p.count; i++) { P.push(p.getX(i), p.getY(i), p.getZ(i) + zc); N.push(n.getX(i), n.getY(i), n.getZ(i)); C.push(c, c, c, 1); A.push(r, 0); B.push(0, id); } for (let i = 0; i < g.index.count; i++) ix.push(g.index.getX(i) + o); }; box(.235, .068, .03, 0, .02, .5, 0); box(.03, .03, .1, -.055, .02, .5, 0); box(.219, .054, .002, .0158, .25, .1, 12);
  const g = new T.BufferGeometry(); for (const [k, a, q] of [['position', P, 3], ['normal', N, 3], ['color', C, 4], ['uv2', A, 2], ['uv3', B, 2]]) g.setAttribute(k, new T.Float32BufferAttribute(a, q)); g.setIndex(ix); const m = paintMat(null), u = m.userData.u; for (const k in u) if (cv.u[k]) u[k] = cv.u[k]; const o = new T.Mesh(g, m); o.position.set(0, y, z); o.rotation.set(-.06, -.28 * Math.sign(-e[0] || 1), 0, 'YXZ'); cv.body.add(o); cv.mir = [...cv.mir, [12, [0, y, z]]]; return o; }

export function cabin(cv, on, D, spec, fuel, dt) { let c = cv.cabin; if (!c) { if (!on || !FIT[cv.id] || !cv.s.sw || !cv.part.steer) return; c = cv.cabin = { d: new Dash(cv, spec), r: rear(cv, spec) }; } if (c.on !== on) { c.on = on; c.d.g.visible = on; if (c.r) c.r.visible = on; } if (on) c.d.tick(D, fuel, dt); }
