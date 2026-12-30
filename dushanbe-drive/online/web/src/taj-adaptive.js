// Только для сцены поездки. Настройки качества, DPR меню и профиль города
// не записываем. Текст и управление живут в DOM, вне буфера WebGL.
const WINDOW = 1.5;
const round = value => Math.round(value * 100) / 100;

export class Adaptive {
  constructor(journey) {
    const a = this.app = journey.app;
    this.initial = { pr: a.pr, fx: a.post.fx };
    this.stalled = 0;
    this.retry = 0;
    this.probe = null;
    this.reset();
  }
  reset() {
    this.time = this.count = this.slow = this.bad = this.good = 0;
    // Загрузка шейдеров и переразмещение буферов искажают первые замеры.
    this.settle = 1;
  }
  apply(pr, fx) {
    const a = this.app;
    if (pr === a.pr && fx === a.post.fx) return;
    this.raised = pr > a.pr || (fx && !a.post.fx);
    if (a.post.fx !== fx) a.post.rich(fx);
    a.pr = pr;
    if (a.state !== 'lost') a.size();
    this.reset();
  }
  update(seconds) {
    const a = this.app;
    if (!a) return;
    const auto = a.save?.set?.qa;
    if (a.fixed || auto === 0 || auto === false || a.state === 'lost' ||
        globalThis.document?.hidden || !Number.isFinite(seconds) || seconds <= 0 || seconds > 1) {
      this.reset();
      this.probe = null;
      this.raised = false;
      this.stalled = 0;
      return;
    }
    const dt = Math.min(seconds, .1);
    if (this.settle > 0) {
      this.settle -= dt;
      return;
    }
    this.time += dt;
    this.count++;
    if (dt > 1/28) this.slow++;
    if (this.time < WINDOW) return;

    const frame = this.time / this.count, slow = this.slow / this.count;
    this.time = this.count = this.slow = 0;
    // 30 Гц на энергосбережении считаем стабильным режимом. Единичная
    // заминка во время подгрузки не должна приводить к размытию картинки.
    this.bad = frame > 1/28 && slow > .25 ? this.bad + 1 : 0;
    this.good = frame < 1/50 && slow < .04 ? this.good + 1 : 0;
    if (this.retry) this.retry--;
    if (!this.bad) {
      this.probe = null;
      this.raised = false;
    }
    if (!this.bad || Math.abs(frame - this.stalled) > this.stalled * .15) this.stalled = 0;
    const ceiling = a.prMax || this.initial.pr;
    if (this.bad >= 2 && !this.stalled) {
      this.bad = 0;
      // Если после повышения сразу упал FPS, откладываем повтор на 45 с.
      if (this.raised) this.retry = 30;
      // Сначала экономим на дополнительных проходах, сохраняя чёткость.
      if (a.post.fx) return this.apply(a.pr, false);
      if (this.probe && frame >= this.probe.frame * .94) {
        // Если снижение разрешения не помогло, вернём чёткость и
        // не будем повторять попытку, пока нагрузка не изменится.
        const prev = this.probe.pr;
        this.probe = null;
        this.stalled = frame;
        return this.apply(Math.min(prev, ceiling), false);
      }
      const floor = Math.min(ceiling, a.q ? .85 : .65);
      if (a.pr <= floor) return;
      const scale = Math.max(.84, Math.min(.93, Math.sqrt(1 / (34 * frame))));
      this.probe = { frame, pr: a.pr };
      this.apply(Math.min(ceiling, Math.max(floor, round(a.pr * scale))), false);
    } else if (this.good >= 5 && !this.retry) {
      this.good = 0;
      if (a.pr < ceiling) {
        const next = round(a.pr * 1.12);
        this.apply(next >= ceiling - .03 ? ceiling : next, a.post.fx);
      } else if (this.initial.fx && !a.post.fx) this.apply(a.pr, true);
    }
  }
  dispose() {
    if (!this.app) return;
    this.apply(this.initial.pr, this.initial.fx);
    this.app = null;
  }
}
