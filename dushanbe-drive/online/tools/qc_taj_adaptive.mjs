// Run with node tools/qc_taj_adaptive.mjs. Deterministic frame traces, no WebGL.
import assert from 'node:assert/strict';
import { Adaptive } from '../web/src/taj-adaptive.js';

function trip({ q = 2, fx = true, pr = 2, prMax = 2, qa = 1, fixed = false } = {}) {
  const changes = [];
  const app = {
    q, pr, prMax, fixed, save: { set: Object.freeze({ qa, q }) },
    post: { fx, rich(on) { this.fx = on; } },
    size() { changes.push([this.pr, this.post.fx]); },
    store() { assert.fail('Journey must not write permanent settings'); }
  };
  const adaptive = new Adaptive({ app });
  function run(fps, seconds) {
    for (let i = 0; i < fps * seconds; i++) adaptive.update(1 / fps);
  }
  return { app, adaptive, run, changes };
}

// Typical 30 Hz power saver, isolated shader stalls and a tab switch.
{
  const { run, adaptive, changes } = trip();
  run(30, 30);
  for (let i = 0; i < 10; i++) { adaptive.update(.7); run(60, 1); }
  run(20, 2);
  adaptive.update(8);
  run(20, 2);
  globalThis.document = { hidden: true };
  run(10, 10);
  delete globalThis.document;
  run(20, 2);
  run(60, 20);
  adaptive.dispose();
  assert.deepEqual(changes, []);
}

for (const settings of [{ fixed: true }, { qa: 0 }, { qa: false }]) {
  const { run, changes, adaptive } = trip({ ...settings, pr: 1 });
  run(15, 60);
  run(60, 60);
  adaptive.dispose();
  assert.deepEqual(changes, []);
}

// Sustained pressure. 30–45 FPS holds the current level. Recovery is slower.
{
  const { app, run, changes, adaptive } = trip();
  run(20, 3);
  assert.deepEqual(changes, []);
  run(20, 2);
  assert.deepEqual(changes, [[2, false]]);
  run(20, 4);
  assert.deepEqual(changes.at(-1), [1.68, false]);
  run(30, 8);
  run(45, 8);
  run(60, 5);
  assert.equal(changes.length, 2);
  run(60, 25);
  assert.deepEqual(changes.slice(2), [[1.88, false], [2, false], [2, true]]);
  assert.equal(app.q, 2);
  console.log('20 → 30 → 45 → 60 FPS, [DPR, FX]', JSON.stringify(changes));
  run(20, 9);
  adaptive.dispose();
  assert.equal(app.pr, 2);
  assert.equal(app.post.fx, true);
  const n = changes.length;
  adaptive.dispose();
  run(10, 30);
  assert.equal(changes.length, n);
}

// Fixed frame cost, e.g. CPU bottleneck. Stop shrinking when it has no effect.
{
  const { changes, run } = trip({ fx: false });
  run(20, 120);
  assert.deepEqual(changes, [[1.68, false], [2, false]]);
  console.log('CPU plateau, 120 s', JSON.stringify(changes));
}

// Re-enabling FX immediately overloads the device. Back off before retrying.
{
  const { app, run, changes } = trip();
  for (let i = 0; i < 50; i++) run(app.post.fx ? 20 : 60, 1);
  assert.deepEqual(changes, [[2, false], [2, true], [2, false]]);
  run(60, 20);
  assert.equal(app.post.fx, true);
}

// Synthetic GPU cost = 10 ms + 50 ms at DPR 2, proportional to pixel count.
{
  const { app, changes, adaptive } = trip({ fx: false });
  const cost = () => .010 + .050 * (app.pr / 2) ** 2;
  const initial = 1 / cost();
  for (let t = 0; t < 60; t += cost()) adaptive.update(cost());
  assert.ok(1 / cost() >= 28);
  assert.ok(changes.length < 6);
  console.log('Simulated GPU', initial.toFixed(1), '→', (1 / cost()).toFixed(1), 'FPS', JSON.stringify(changes));
}

// Floors depend on the profile. No effects are forced on at recovery.
// A previously tuned DPR can rise to prMax, but is restored on exit.
for (const [q, floor] of [[0, .65], [1, .85]]) {
  const { app, adaptive, run } = trip({ q, fx: false, pr: floor + .03, prMax: 1 });
  run(20, 5);
  assert.equal(app.pr, floor);
  run(60, 70);
  assert.equal(app.pr, 1);
  assert.equal(app.post.fx, false);
  adaptive.dispose();
  assert.equal(app.pr, floor + .03);
  assert.equal(app.q, q);
}
console.log('Adaptive checks passed');
