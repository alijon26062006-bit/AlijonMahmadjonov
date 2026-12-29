// Два оборота коленвала за цикл. Порядок импульсов в двух ветвях
// выхлопа даёт неровный бас V8 или ровный звук рядной шестёрки.
// Частоты резонансов и уровни подобраны для игры, это не записи.
const voices = {
  w124: { exhaust: 145, intake: 780, balance: .16, brightness: .92, level: .95, cabin: .68 },
  w212: { exhaust: 128, intake: 1060, balance: .41, brightness: 1.23, level: 1.04, cabin: .6 },
  cls63: { exhaust: 114, intake: 990, balance: .49, brightness: 1.18, level: 1.08, cabin: .54 },
  w222: { exhaust: 103, intake: 680, balance: .23, brightness: .8, level: .84, cabin: .42 },
  g463: { exhaust: 96, intake: 850, balance: .56, brightness: 1.08, level: 1.15, cabin: .73 }
};

function pulseWave(c, cylinders, balance, intake) {
  const re = new Float32Array(97), im = new Float32Array(97);
  const banks = cylinders === 8 ? [1,-1,1,1,-1,1,-1,-1] : [1,-1,1,-1,1,-1];
  for (let h = 1; h < re.length; h++) {
    const order = h / cylinders;
    const envelope = intake ? order / (1 + order ** 2) : 1 / (1 + .25 * order ** 1.6);
    for (let i = 0; i < cylinders; i++) {
      const phase = 2 * Math.PI * order * (i + banks[i] * .036);
      const pulse = envelope * (1 + banks[i] * balance + .045 * Math.sin(i * 7));
      re[h] += pulse * Math.cos(phase);
      im[h] += pulse * Math.sin(phase);
    }
  }
  return c.createPeriodicWave(re, im);
}

export class Motor {
  constructor(sound) {
    this.s = sound;
    this.waves = new Map();
    const c = sound.c;
    this.out = sound.g(sound.fx, 0);
    const filter = (type, target, q) => {
      const b = c.createBiquadFilter();
      b.type = type;
      b.Q.value = q;
      b.connect(target);
      return b;
    };
    this.tone = filter('lowpass', this.out, -.5);
    this.pipe = filter('peaking', this.tone, 1.05);
    this.pipe.gain.value = 6;
    this.inlet = filter('bandpass', this.tone, 1.2);
    this.air = sound.g(this.inlet, 0);
    const noise = c.createBufferSource();
    noise.buffer = sound.nb;
    noise.loop = true;
    noise.connect(this.air);
    noise.start();
    this.breath = sound.g(this.inlet, 0);
    this.sources = [this.pipe, this.breath].map(target => {
      const osc = c.createOscillator();
      osc.connect(target);
      osc.start();
      return osc;
    });
    // Небольшое биение на холостом ходу, без случайных скачков между кадрами.
    const flutter = c.createOscillator();
    flutter.frequency.value = 3.7;
    this.vibration = sound.g(this.sources[0].detune, 0);
    this.vibration.connect(this.sources[1].detune);
    flutter.connect(this.vibration);
    flutter.start();
  }

  update(d, audible, inside) {
    const B = d.box, id = B.s.id, p = voices[id];
    if (!p || !audible) {
      if (this.running) this.stop();
      return !!p;
    }
    const s = this.s, rpm = B.n, x = Math.min(1, B.frac), load = B.load;
    if (this.id !== id) {
      if (!this.waves.has(id)) {
        this.waves.set(id, [pulseWave(s.c, B.G.cyl, p.balance, false),
          pulseWave(s.c, B.G.cyl, -.18, true)]);
      }
      this.sources.forEach((osc, i) => osc.setPeriodicWave(this.waves.get(id)[i]));
      this.pipe.frequency.value = p.exhaust;
      this.id = id;
    }
    this.running = true;
    const damage = d.hurt?.eng || 0;
    for (const osc of this.sources) s.to(osc.frequency, Math.max(1, rpm / 120), .016);
    s.to(this.vibration.gain, 3 + 13 * (1 - x) ** 4 + damage * 45);
    s.to(this.inlet.frequency, p.intake * (.65 + .8 * x), .04);
    s.to(this.breath.gain, .12 + load * .95, .025);
    s.to(this.air.gain, .025 + .25 * load + .08 * x, .03);
    const cutoff = (265 + 1250 * x + 2300 * load) * p.brightness;
    s.to(this.tone.frequency, cutoff * (inside ? p.cabin : 1), .028);
    const level = (.077 + .115 * x + load * .2) * p.level;
    s.to(this.out.gain, level * (inside ? .82 : 1) * (B.limited ? .36 : 1), .022);
    return true;
  }

  stop() {
    this.running = false;
    this.s.to(this.out.gain, 0, .025);
  }
}
