// Физика машины игрока: одно твёрдое тело, четыре независимых колеса с пружинами, шины со скольжением,
// мотор с кривой момента, сцепление, механика и гидротрансформатор. Без графики и страницы — проверяется отдельно (tools/drive/test.mjs).
// Оси: x вправо, y вверх, вперёд −z. Шаг 1/120 с.
const G = 9.81, H = 1 / 120, RPM = 30 / Math.PI, clamp = (v, a, b) => v < a ? a : v > b ? b : v, lerp = (a, b, t) => a + (b - a) * t;
const curve = (P, x) => { if (x <= P[0][0]) return P[0][1] * Math.max(0, x / P[0][0]); for (let i = 1; i < P.length; i++) if (x <= P[i][0]) { const a = P[i - 1], b = P[i]; return lerp(a[1], b[1], (x - a[0]) / (b[0] - a[0])); } const e = P[P.length - 1]; return Math.max(0, e[1] * (1 - (x - e[0]) / 400)); };

export function createVehicle({ ground, rough = () => 0, on = () => {} }) {
  let S = null, kind = '';
  const p = { x: 0, y: 0, z: 0 }, v = { x: 0, y: 0, z: 0 }, w = { x: 0, y: 0, z: 0 }, q = { x: 0, y: 0, z: 0, w: 1 }, R = new Float64Array(9), wheels = [];
  const input = { gas: 0, brake: 0, steer: 0, clutch: 0, hand: 0 }; // hand: рычаг ручника 0…1
  const st = { on: false, crank: 0, rpm: 0, sel: 'P', gear: 0, shift: 0, next: 0, speed: 0, side: 0, steer: 0, power: 1, tr: 1, slip: 0, lock: 0, ground: 4, load: 0, clutch: 0, stalled: false, grind: 0, air: 0, bumpHit: 0, box: 'auto', assist: 'full' };
  // assist — помощь на механике: 'full' всё сам, 'clutch' сцепление само, 'none' всё руками
  let we = 0, acc = 0, lastShift = 0, time = 0, M = 1, Ix = 1, Iy = 1, Iz = 1, sp = 1, wbL = 2.8, spinning = false, ax = 0, ay = 0, dir = 0;

  function setCar(k, spec) {
    kind = k; S = spec; M = S.mass; const L = S.L, W = S.W, h = S.H; Ix = M / 12 * (L * L + h * h) * 0.92; Iy = M / 12 * (L * L + W * W) * 0.96; Iz = M / 12 * (W * W + h * h) * 1.25; // тангаж, рыскание, крен
    wheels.length = 0; const [uf, ur] = S.wb, c = S.cg[1] + (uf + ur) / 2; wbL = uf - ur; st.cgU = c; st.box = S.box;
    for (const [n, u, f] of [['F', uf, true], ['R', ur, false]]) for (const s of [-1, 1]) {
      const share = f ? (c - ur) / wbL : (uf - c) / wbL, m = M * share / 2, k0 = (2 * Math.PI * S.ride[f ? 0 : 1]) ** 2 * m;
      wheels.push({ n: n + (s < 0 ? 'L' : 'R'), f, s, x: s * S.tr / 2, z: -(u - c), m, k: k0, c: 2 * S.ride[2] * Math.sqrt(k0 * m), sag: m * G / k0, up: 0, w: 0, a: 0, load: m * G, slip: 0, skid: 0, on: true, g: null, drive: S.drive === '4' || (S.drive === 'f') === f, wx: 0, wy: 0, wz: 0 });
    }
    st.gear = 0; st.next = 0; st.shift = 0;
  }
  function mat() { const { x, y, z, w: c } = q; R[0] = 1 - 2 * (y * y + z * z); R[1] = 2 * (x * y - z * c); R[2] = 2 * (x * z + y * c); R[3] = 2 * (x * y + z * c); R[4] = 1 - 2 * (x * x + z * z); R[5] = 2 * (y * z - x * c); R[6] = 2 * (x * z - y * c); R[7] = 2 * (y * z + x * c); R[8] = 1 - 2 * (x * x + y * y); }
  function place(x, y, z, yaw, speed = 0) { // поставить машину на землю
    const fx = -Math.sin(yaw), fz = -Math.cos(yaw), L = wbL / 2, W = S.tr / 2, yf = ground(x + fx * L, z + fz * L, y), yb = ground(x - fx * L, z - fz * L, y), yl = ground(x + fz * W, z - fx * W, y), yr = ground(x - fz * W, z + fx * W, y);
    const pt = Math.atan2(yf - yb, wbL), rl = Math.atan2(yr - yl, S.tr), c = [Math.cos(yaw / 2), Math.cos(pt / 2), Math.cos(rl / 2)], s = [Math.sin(yaw / 2), Math.sin(pt / 2), Math.sin(rl / 2)];
    q.x = c[0] * s[1] * c[2] + s[0] * c[1] * s[2]; q.y = s[0] * c[1] * c[2] - c[0] * s[1] * s[2]; q.z = c[0] * c[1] * s[2] - s[0] * s[1] * c[2]; q.w = c[0] * c[1] * c[2] + s[0] * s[1] * s[2]; mat();
    const u = st.cgU, h = S.cg[0], y0 = (yf + yb) / 2; p.x = x + R[1] * h - R[2] * u; p.y = y0 + R[4] * h - R[5] * u; p.z = z + R[7] * h - R[8] * u;
    v.x = -R[2] * speed; v.y = -R[5] * speed; v.z = -R[8] * speed; w.x = w.y = w.z = 0; st.speed = speed; st.steer = 0; acc = 0; ax = ay = 0;
    for (const o of wheels) { o.up = 0; o.w = speed / S.r; o.g = null; o.slip = o.skid = 0; }
    if (st.on && Math.abs(speed) > 1 && st.sel === 'P') { st.sel = 'D'; if (st.box === 'manual') st.gear = 1; }
    if (st.on && Math.abs(speed) > 1) { let g = 1; while (g < S.gears.length && Math.abs(speed) / S.r * S.gears[g - 1] * S.final * RPM > S.red * 0.62) g++; st.gear = g; we = clamp(Math.abs(speed) / S.r * S.gears[g - 1] * S.final, S.idle / RPM, S.red / RPM); }
  }
  // ---------- коробка ----------
  const ratio = g => g > 0 ? S.gears[g - 1] * S.final : g < 0 ? -S.rev * S.final : 0;
  function select(s) { // P R N D у автомата; на механике — R, N, 1…5
    const slow = Math.abs(st.speed);
    if (st.box === 'auto' || st.assist === 'full') {
      if (s === st.sel) return true; if (s === 'P' && slow > 1) return on('msg', 'Сначала остановитесь, потом «P»'), false; if ((s === 'R' && st.speed > 1.2) || (s === 'D' && st.speed < -1.2)) return on('msg', 'Сначала остановитесь'), false;
      st.sel = s; st.gear = s === 'D' ? 1 : s === 'R' ? -1 : 0; st.shift = 0; if (s === 'D' && slow > 3) place2gear(); on('lever'); return true;
    }
    const g = s === 'R' ? -1 : s === 'N' || s === 'P' ? 0 : +s; if (g === st.gear || g > S.gears.length || g < -1) return true;
    if (g === -1 && st.speed > 1.2) return st.grind = 0.5, on('grind'), on('msg', 'Заднюю — только стоя'), false;
    if (st.assist === 'clutch') { st.next = g; st.shift = 0.42; on('lever'); return true; }
    if (g !== 0 && st.clutch < 0.6 && st.on) { st.grind = 0.5; on('grind'); on('msg', 'Выжмите сцепление'); return false; }
    st.gear = g; on('lever'); return true;
  }
  const place2gear = () => { let g = 1; while (g < S.gears.length && st.speed / S.r * ratio(g) * RPM > S.red * 0.6) g++; st.gear = g; };
  function autoShift(dt) { // выбор передачи по газу и оборотам
    if (st.sel !== 'D' || !st.on) return; if (st.shift > 0) { st.shift -= dt; if (st.shift <= 0.16 && st.next) { st.gear = st.next; st.next = 0; on('shift'); } return; }
    lastShift += dt; if (lastShift < 0.55) return; const th = input.gas, wr = Math.abs(dir) / S.r * ratio(st.gear) * RPM, up = lerp(S.idle + 1150, S.red * 0.95, Math.pow(th, 1.6)), dn = lerp(S.idle + 260, S.red * 0.5, Math.pow(th, 2));
    if (st.gear < S.gears.length && wr > up && dir > 0) { st.next = st.gear + 1; st.shift = 0.4; lastShift = 0; }
    else if (st.gear > 1) { let g = st.gear; if (wr < dn) g--; if (g < st.gear && wr * S.gears[g - 1] / S.gears[st.gear - 1] < Math.min(S.red * 0.9, up * 0.97)) { if (th > 0.9 && g > 1 && wr * S.gears[g - 2] / S.gears[st.gear - 1] < S.red * 0.72) g--; st.next = g; st.shift = 0.34; lastShift = 0; } }
  }
  function ignition(want = !st.on) { if (!want) { if (st.on) on('off'); st.on = false; st.crank = 0; return; } if (st.on || st.crank > 0) return; if (st.power <= 0) return on('msg', 'Машина не заводится: проверьте бензин и состояние'); if (st.box === 'auto' && !'PN'.includes(st.sel)) { st.sel = 'N'; st.gear = 0; } st.crank = 0.75; st.stalled = false; on('crank'); }

  // ---------- один шаг 1/120 с ----------
  function step() {
    const dt = H; time += dt; mat(); const fwx = -R[2], fwy = -R[5], fwz = -R[8], upx = R[1], upy = R[4], upz = R[7]; dir = v.x * fwx + v.y * fwy + v.z * fwz; const sideV = v.x * R[0] + v.y * R[3] + v.z * R[6], speed = Math.abs(dir);
    // руль: чем быстрее, тем меньше угол, который даёт палец; у колёс есть своя скорость поворота
    const lim = clamp(Math.atan(wbL * S.mu * G * 1.05 / Math.max(4, dir * dir)) + 0.055, 0.03, 0.6), goal = clamp(input.steer, -1, 1) * lim + clamp(Math.atan2(sideV, Math.max(speed, 3)), -0.3, 0.3) * (speed > 4 && dir > 0 ? 0.35 : 0); // лёгкий сам себе доворот в занос, как у настоящего руля
    st.steer += clamp(goal - st.steer, -dt * 1.9, dt * 1.9); const steer = st.steer; // плюс — вправо
    // педали
    const auto = st.box === 'auto', robot = !auto && st.assist !== 'none'; let gas = st.power > 0 ? clamp(input.gas, 0, 1) : 0, brake = clamp(input.brake, 0, 1), shifting = st.shift > 0;
    if (auto || st.assist === 'full') autoShift(dt); else if (shifting) { st.shift -= dt; if (st.shift < 0.2 && st.next !== st.gear) { st.gear = st.next; on('shift'); } }
    if (shifting) gas *= auto ? 0.45 : 0.1;
    // мотор
    let wDrv = 0, nd = 0; for (const o of wheels) if (o.drive) { wDrv += o.w; nd++; } wDrv /= nd; const gr = st.sel === 'P' && (auto || st.assist === 'full') || st.sel === 'N' && (auto || st.assist === 'full') ? 0 : ratio(st.gear), wg = wDrv * gr; let rpm = we * RPM, Te = 0;
    if (st.crank > 0) { st.crank -= dt; we += (26 - we) * Math.min(1, dt * 12); if (st.crank <= 0) { st.on = true; we = S.idle * 1.35 / RPM; rpm = we * RPM; on('start'); } }
    if (st.on && st.power <= 0) { st.on = false; on('stall'); }
    const drag = (S.torque[2][1] * 0.085 + we * 0.045) * (we > 1 ? 1 : 0);
    if (st.on) { const idle = clamp((S.idle - rpm) / 260 + 0.12, 0, 0.5), full = curve(S.torque, rpm); Te = rpm > S.red ? -drag : full * Math.max(gas * st.power, idle * (gas > 0.05 ? 0.4 : 1)) + (gas > 0.05 ? drag * Math.min(0, gas - 1) : -drag) + (rpm < S.idle ? drag : 0); } else Te = -drag * 1.6;
    // сцепление или гидротрансформатор
    let Tc = 0; st.tr = 1; const J = spinning ? 2.4 / Math.max(1, gr * gr) : (M * S.r * S.r + 5) / Math.max(1, gr * gr);
    if (auto) {
      if (gr) { const peak = S.torque[Math.min(2, S.torque.length - 1)][1], kc = peak / (228 * 228), d = we - wg, top = Math.max(we, wg, 1), sr = clamp(wg / Math.max(we, 1), -1, 1.4), lock = st.gear > 2 && sr > 0.9 && !shifting && gas < 0.95;
        if (lock) Tc = clamp(d / H / (1 / S.inertia + 1 / J) * 0.35 + Te * J / (J + S.inertia), -peak * 1.4, peak * 1.4) + clamp(d, -20, 20);
        else Tc = kc * top * top * clamp(d / top / 0.16, -0.5, 1); st.tr = lock ? 1 : lerp(2.05, 1, clamp(sr / 0.86, 0, 1)); if (spinning) { const cap = Math.abs(d) / H / (1 / S.inertia + 2.2 / J) * 0.7; Tc = clamp(Tc, -cap, cap); } }
    } else {
      const pedal = robot ? (shifting ? 1 : Math.abs(wg) * RPM < 1250 && wg >= -1 ? (gas < 0.03 && speed < 2 ? 1 : clamp(1 - (rpm - S.idle * 0.95) / (1100 + gas * 1500), 0.2, 1)) : 0) : clamp(input.clutch, 0, 1); st.clutch = robot ? pedal : st.clutch + clamp(pedal - st.clutch, -dt * 9, dt * 12);
      if (gr) { const cap = Math.pow(clamp((0.82 - st.clutch) / 0.6, 0, 1), 1.6) * S.torque[2][1] * 1.75; Tc = clamp((we - wg) / H / (1 / S.inertia + 1 / J) * 0.6 + Te * J / (J + S.inertia), -cap, cap); }
      st.tr = 1; if (st.on && !robot && rpm < 380) { st.on = false; st.stalled = true; on('stall'); on('msg', 'Заглохла: выжмите сцепление и заведите'); }
      if (!st.on && st.crank > 0 && gr && st.clutch < 0.5) Tc *= 0.4;
    }
    we = Math.max(0, we + (Te - Tc) / S.inertia * dt); st.rpm = we * RPM; st.load = clamp(Te / S.torque[2][1], -0.2, 1); st.grind = Math.max(0, st.grind - dt);
    const Twheel = Tc * st.tr * gr * 0.93 / nd, park = st.sel === 'P' && (auto || st.assist === 'full');
    // колёса
    let Fx = 0, Fy = -M * G, Fz = 0, Tx = 0, Ty = 0, Tz = 0, slipMax = 0, lockMax = 0, grounded = 0; spinning = false; const Iw = 0.75 * S.r / 0.3, Mq = M / 4, mounts = 0.38;
    for (const o of wheels) { // высота земли под колесом и ход подвески
      const mx = p.x + R[0] * o.x + R[1] * (S.r + mounts - S.cg[0]) + R[2] * o.z, my = p.y + R[3] * o.x + R[4] * (S.r + mounts - S.cg[0]) + R[5] * o.z, mz = p.z + R[6] * o.x + R[7] * (S.r + mounts - S.cg[0]) + R[8] * o.z; let g = ground(mx, mz, my - S.r - mounts, 0.9); const uy = Math.max(0.5, upy);
      if (o.g === null) o.g = g; const rate = Math.max(1.2, speed * 0.75) * dt; o.g += clamp(g - o.g, -Math.max(rate, 0.05), rate); g = o.g + rough(mx, mz, speed); // на бордюр колесо закатывается, а не прыгает
      const len = (my - g) / uy, hub = S.r * 2 + mounts - len, was = o.up; o.up = clamp(hub - S.r, -o.sag, 0.16); o.on = hub - S.r > -o.sag && upy > 0.2; o.rate = clamp((o.up - was) / dt, -4, 4); o.mx = mx - upx * (len); o.my = my - upy * len; o.mz = mz - upz * len;
    }
    for (let i = 0; i < 4; i++) {
      const o = wheels[i], pair = wheels[i ^ 1]; o.brake = brake * S.brake * (st.brk ?? 1) * (o.f ? 0.68 : 0.32) * M * G * 0.5 * S.r * 1.12 + (o.f ? 0 : input.hand * M * G * 0.42 * S.r) + (park && o.drive ? 9000 : 0);
      if (!o.on) { o.load = 0; o.slip = o.skid = 0; o.a += o.w * dt; o.w += clamp((o.drive ? wDrv : 0) - o.w, -40 * dt, 40 * dt); if (o.brake > 200) o.w *= 0.9; continue; } grounded++;
      let N = o.k * (o.up + o.sag) + o.c * o.rate * (o.rate > 0 ? 0.8 : 1.15) + o.k * S.bar[o.f ? 0 : 1] * (o.up - pair.up); if (o.up > 0.075) N += (o.up - 0.075) * o.k * 7; N = clamp(N, 0, M * G * 2.2); o.load = N; if (o.up > 0.1 && o.rate > 0.9) st.bumpHit = Math.max(st.bumpHit, o.rate);
      const a = o.f ? steer : 0, c = Math.cos(a), s = Math.sin(a), hx = R[0] * s - R[2] * c, hy = R[3] * s - R[5] * c, hz = R[6] * s - R[8] * c, sx = R[0] * c + R[2] * s, sy = R[3] * c + R[5] * s, sz = R[6] * c + R[8] * s;
      const rx = o.mx - p.x, ry = o.my - p.y, rz = o.mz - p.z, vx = v.x + w.y * rz - w.z * ry, vy = v.y + w.z * rx - w.x * rz, vz = v.z + w.x * ry - w.y * rx, vl = vx * hx + vy * hy + vz * hz, vs = vx * sx + vy * sy + vz * sz;
      const mu = S.mu * (st.grip ?? 1) * (1 - 0.055 * (N / (M * G / 4) - 1)), max = mu * N, Td = o.drive ? Twheel : 0, Tb = o.brake + 0.013 * N * S.r, roll = vl / S.r;
      const hold = -clamp(vl * Mq / dt * 0.45, -Tb / S.r, Tb / S.r); let want = Td / S.r + (o.w - roll) * Iw / (dt * S.r) * 0.6 + hold, F, slide = false; // сила, при которой колесо катится без проскальзывания
      if (S.abs && Math.abs(hold) > max * 0.93 && speed > 1.5 && !(input.hand > 0.3 && !o.f)) want = clamp(want, -max * 0.93, max * 0.93); if (S.tcs && o.drive && Math.abs(Td / S.r) > max * 0.9 && !(input.hand > 0.3)) want = clamp(want, -max * 0.9, max * 0.9);
      let L; if (Math.abs(want) > max) { // пробуксовка или блокировка: сила направлена против скольжения
        slide = true; let wn = o.w + Td / Iw * dt; const vrel = vl - o.w * S.r, tot = Math.hypot(vrel, vs) + 1e-3, k = max * 0.84; F = Math.abs(vrel) > 0.3 ? -k * vrel / tot : Math.sign(want) * k; L = -k * vs / tot * Math.min(1, tot / 0.8); wn -= F * S.r / Iw * dt; const br = Tb / Iw * dt; wn = Math.abs(wn) < br ? 0 : wn - Math.sign(wn) * br;
        if (want > 0 ? wn < roll && Td / S.r < max : wn > roll) { if (Tb < max * S.r) wn = roll; } { const top = o.drive && gr ? Math.min(260, S.red * 1.12 / RPM / Math.abs(gr) + 2) : 260; o.w = clamp(wn, -Math.max(top, Math.abs(roll)), Math.max(top, Math.abs(roll))); } if (Td && Math.abs(o.w) > Math.abs(roll) + 1) spinning = true;
      } else { F = want; o.w = roll; const al = Math.atan2(vs, Math.abs(vl) + 0.9), room = Math.sqrt(Math.max(0, max * max - F * F)), B = o.f ? 8.2 : 9.4; L = -Math.sin(1.45 * Math.atan(B * al)) * max; L = clamp(L, -room, room); o.al = al; }
      if (Math.abs(vs) < 1.5) L = clamp(L, -Math.abs(vs) * Mq / dt * 0.5, Math.abs(vs) * Mq / dt * 0.5);
      o.a += o.w * dt; const drift = Math.hypot(slide ? vl - o.w * S.r : 0, vs); o.skid = slide ? clamp(drift / 4, 0, 1) : clamp((Math.abs(o.al || 0) - 0.13) * 5, 0, 1) * clamp(speed / 6, 0, 1); slipMax = Math.max(slipMax, o.skid); if (slide && Math.abs(o.w) < Math.abs(roll) * 0.4) lockMax = Math.max(lockMax, o.skid);
      const fx = upx * N + hx * F + sx * L, fy = upy * N + hy * F + sy * L, fz = upz * N + hz * F + sz * L; Fx += fx; Fy += fy; Fz += fz;
      const lift = 0.13, qx = rx + upx * lift, qy = ry + upy * lift, qz = rz + upz * lift; Tx += qy * fz - qz * fy; Ty += qz * fx - qx * fz; Tz += qx * fy - qy * fx; // рычаги подвески передают силу чуть выше земли
    }
    st.slip = slipMax; st.lock = lockMax; st.ground = grounded; st.air = grounded ? 0 : st.air + dt;
    { const V = Math.hypot(v.x, v.y, v.z), D = 0.6 * S.cd * V; Fx -= v.x * D; Fy -= v.y * D; Fz -= v.z * D; }
    // днище и крыша не проваливаются
    const hl = S.L / 2 - 0.1, hw = S.W / 2 - 0.08; for (const [x, y, z] of [[hw, 0.2, hl], [-hw, 0.2, hl], [hw, 0.2, -hl], [-hw, 0.2, -hl], [hw * 0.75, S.H, 0.7], [-hw * 0.75, S.H, 0.7], [hw * 0.75, S.H, -0.5], [-hw * 0.75, S.H, -0.5]]) {
      if (y > 1 && upy > 0.6) continue; const ly = y - S.cg[0], lz = z + st.cgU, rx = R[0] * x + R[1] * ly + R[2] * lz, ry = R[3] * x + R[4] * ly + R[5] * lz, rz = R[6] * x + R[7] * ly + R[8] * lz, d = ground(p.x + rx, p.z + rz, p.y - 0.4, 0.9) - p.y - ry; if (d <= 0) continue;
      const vx = v.x + w.y * rz - w.z * ry, vy = v.y + w.z * rx - w.x * rz, vz = v.z + w.x * ry - w.y * rx, N = clamp(d * M * 110 - vy * M * 5, 0, M * 40), h = Math.hypot(vx, vz) + 0.05, fx = -vx / h * N * 0.4, fz = -vz / h * N * 0.4; Fx += fx; Fy += N; Fz += fz; Tx += ry * fz - rz * N; Ty += rz * fx - rx * fz; Tz += rx * N - ry * fx;
    }
    v.x += Fx / M * dt; v.y += Fy / M * dt; v.z += Fz / M * dt; ax += ((Fx * fwx + Fy * fwy + Fz * fwz) / M - ax) * 0.2; ay += ((Fx * R[0] + Fz * R[6]) / M - ay) * 0.2;
    { const a = (R[0] * Tx + R[3] * Ty + R[6] * Tz) / Ix, b = (R[1] * Tx + R[4] * Ty + R[7] * Tz) / Iy, c = (R[2] * Tx + R[5] * Ty + R[8] * Tz) / Iz; w.x += (R[0] * a + R[1] * b + R[2] * c) * dt; w.y += (R[3] * a + R[4] * b + R[5] * c) * dt; w.z += (R[6] * a + R[7] * b + R[8] * c) * dt; const k = 1 - 0.12 * dt; w.x *= k; w.y *= k; w.z *= k; }
    // стоит на тормозе — не ползёт
    if (speed < 0.12 && Math.abs(sideV) < 0.12 && grounded > 2 && (brake > 0.1 || input.hand > 0.4 || park || (!st.on && st.gear && st.clutch < 0.5))) { const k = speed < 0.04 ? 0 : 0.7; v.x *= k; v.z *= k; w.y *= k; }
    p.x += v.x * dt; p.y += v.y * dt; p.z += v.z * dt;
    const hx = w.x * dt / 2, hy = w.y * dt / 2, hz = w.z * dt / 2, { x, y, z, w: c } = q; q.x += hx * c + hy * z - hz * y; q.y += hy * c + hz * x - hx * z; q.z += hz * c + hx * y - hy * x; q.w += -hx * x - hy * y - hz * z; const n = 1 / Math.hypot(q.x, q.y, q.z, q.w); q.x *= n; q.y *= n; q.z *= n; q.w *= n;
    st.speed = dir; st.side = sideV; st.ax = ax; st.ay = ay;
  }
  // Удар: точка, направление наружу от препятствия (nx, nz), скорость и масса препятствия. Возвращает скорость удара.
  function impact(x, y, z, nx, nz, pen = 0, ov = null, oInv = 0, e = 0.12, mu = 0.35) {
    if (pen > 0) { p.x += nx * pen; p.z += nz * pen; } const rx = x - p.x, ry = clamp(y - p.y, -0.15, 0.1), rz = z - p.z, vx = v.x + w.y * rz - w.z * ry - (ov?.x || 0), vz = v.z + w.x * ry - w.y * rx - (ov?.z || 0), vn = vx * nx + vz * nz; if (vn >= 0) return 0;
    const cy = rz * nx - rx * nz, k = 1 / M + cy * cy / Iy + oInv, j = -(1 + e) * vn / k, tx = -nz, tz = nx, vt = vx * tx + vz * tz, ct = rz * tx - rx * tz, jt = clamp(-vt / (1 / M + ct * ct / Iy + oInv), -mu * j, mu * j), fx = nx * j + tx * jt, fz = nz * j + tz * jt;
    v.x += fx / M; v.z += fz / M; w.y += (rz * fx - rx * fz) / Iy; w.x += ry * fz / Ix * 0.35; w.z -= ry * fx / Iz * 0.35; if (ov) { ov.x -= fx * oInv; ov.z -= fz * oInv; } mat(); st.speed = v.x * -R[2] + v.y * -R[5] + v.z * -R[8]; return -vn;
  }
  return {
    p, v, w, q, R, st, input, wheels, setCar, place, select, ignition, impact, get spec() { return S; }, get kind() { return kind; },
    scale(k) { v.x *= k; v.z *= k; for (const o of wheels) o.w *= k; st.speed *= k; },
    get yaw() { return Math.atan2(R[2], R[8]); }, get up() { return R[4]; },
    origin(o) { const h = S.cg[0], u = st.cgU; o.x = p.x - R[1] * h + R[2] * u; o.y = p.y - R[4] * h + R[5] * u; o.z = p.z - R[7] * h + R[8] * u; return o; }, // точка на земле под серединой машины
    update(dt, each) { acc = Math.min(acc + dt, 0.1); let n = 0; while (acc >= H) { acc -= H; step(); if (each && n++ % 2 === 0) each(); } mat(); }, get rest() { return acc; },
    shiftUp() { if (st.box === 'auto' || st.assist === 'full') return select({ P: 'R', R: 'N', N: 'D', D: 'D' }[st.sel]); return select(st.gear + 1 === 0 ? 'N' : String(Math.min(S.gears.length, st.gear + 1))); },
    shiftDown() { if (st.box === 'auto' || st.assist === 'full') return select({ P: 'P', R: 'P', N: 'R', D: 'N' }[st.sel]); return select(st.gear - 1 === -1 ? 'R' : st.gear - 1 === 0 ? 'N' : String(Math.max(-1, st.gear - 1))); },
    label() { return st.box === 'auto' || st.assist === 'full' ? st.sel === 'D' ? 'D' + st.gear : st.sel : st.gear === 0 ? 'N' : st.gear < 0 ? 'R' : String(st.gear); },
  };
}
