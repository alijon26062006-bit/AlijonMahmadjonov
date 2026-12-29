// Локальное окружение в поездке по стране. Переиспользуем загруженные
// модели города на время поездки, без копирования геометрии и текстур.
import * as T from 'three';
import { U } from './world.js';
import { trafficTint } from './cars.js';
import { dist, clamp } from './taj-data.js';
import { lanes, connect, locate, safeSpeed } from './taj-lanes.js';

const mat = new T.Matrix4(), rot = new T.Euler(), probe = {};
const pick = a => a[Math.floor(Math.random()*a.length)];

export class LocalTraffic {
  constructor(app, root, landscape) {
    this.w = landscape; this.c = app.crowd; this.people = app.people.k;
    this.ids = Object.keys(this.c.k).filter(k => k !== 'bus' && k !== 'truck');
    this.limit = [Math.round((landscape.low ? 5 : 9)*(app.save.set.cars || 0)),
      Math.round((landscape.low ? 7 : 14)*(app.save.set.people || 0))];
    this.cache = new WeakMap(); this.routes = [[],[]]; this.actors = [];
    this.origin = null; this.time = this.spawnAt = 0;
    this.home = [this.c.g,...this.people].map(o => [o,o.parent,o.visible]);
    this.group = new T.Group(); root.add(this.group);
    for (const [o] of this.home) { this.group.add(o); o.visible = false; }
    this.see0 = this.c.see0; this.c.see0 = null;
  }
  rebuild(p) {
    this.origin = {x:p.x,z:p.z}; this.version = this.w.version;
    const all = [];
    this.routes = [[],[]];
    for (const cell of this.w.cells.values()) {
      if (dist(cell,p) > 890) continue;
      for (const path of cell.paths) {
        if (!this.cache.has(path)) this.cache.set(path,lanes(path));
        for (const r of this.cache.get(path)) {
          all.push(r);
          if (r.length < (r.walk ? 12 : 28)) continue;
          for (let s = 3; s < r.length; s+=24) {
            const d = dist(locate(r,s,probe),p);
            if (d < (r.walk ? 125 : 165)) this.routes[+r.walk].push([r,s]);
          }
        }
      }
    }
    connect(all);
  }
  spawn(p,first) {
    for (const walk of [false,true]) {
      const choices = this.routes[+walk];
      if (!choices.length || !(walk ? this.people : this.ids).length) continue;
      let n = this.limit[+walk]-this.actors.filter(a=>a.walk===walk).length;
      for (let i=0; i<50 && n>0; i++) {
        const [r,s0] = pick(choices);
        const s = clamp(s0+24*Math.random()-12,1,r.length-2);
        if (!walk && !r.next && s > r.length-17) continue;
        // Сначала выбираем сквозной маршрут. Машины на коротких тупиках
        // остаются припаркованными у конца улицы.
        if (!walk && i < 30 && !r.next && dist(p,r.pts.at(-1))<100) continue;
        const a = locate(r,s,{r,s,walk,dir:1,ph:Math.random()*16});
        const d = dist(p,a);
        if (d < (first ? 11 : walk ? 50 : 75) || d > (walk ? 86 : 124)) continue;
        if (this.actors.some(b => dist(a,b) < (walk && b.walk ? 6 : walk || b.walk ? 3 : 19))) continue;
        if (!this.w.atlas.border.inside(a.x,a.z)) continue;
        a.id = pick(walk ? this.people : this.ids); a.tint = walk ? null : trafficTint(Math.random);
        a.rel = .75+Math.random()*.24;
        a.v = walk ? a.rel*1.65 : a.rel*(r.kind > 5 ? 6.4 : 10);
        a.yaw = Math.atan2(-a.dx,-a.dz);
        this.actors.push(a); n--;
      }
    }
  }
  step(a,dt,me) {
    const r = a.r, left = r.length-a.s;
    if (a.walk) {
      if (a.pause > 0) { a.pause -= dt; a.v = 0; }
      else {
        if (left <= .5 && !r.next && a.dir>0 || a.s < .5 && a.dir<0) {
          a.dir *= -1; a.pause = 1+Math.random()*3;
        }
        a.v = a.rel*1.65;
        const d = dist(a,me);
        if (d < (me.walk ? 1.2 : 3.3) && (me.x-a.x)*a.dx+(me.z-a.z)*a.dz > 0) a.v = 0;
      }
      a.ph += a.v*dt*10.5;
    } else {
      let v = a.rel*(r.kind >= 6 ? 6.4 : r.kind >= 3 ? 10.5 : 14.5);
      if (!r.next) v = Math.min(v,Math.sqrt(7*Math.max(0,left-4)));
      if (left < 21 && r.turn) { v = Math.min(v,5); a.blink = r.turn; a.until = this.time+1.15; }
      v = safeSpeed(a,me,v);
      for (const b of this.actors) if (a!==b) v = safeSpeed(a,b,v);
      a.brake = v < a.v-.2 || v < .5;
      a.v += clamp(v-a.v,-dt*7,dt*2.25);
      a.parked = a.v < .15 ? (a.parked || 0) + dt : 0;
    }
    a.s += a.v*a.dir*dt;
    if (a.s >= r.length && r.next) { a.s -= r.length; a.r = r.next; }
    locate(a.r,a.s,a); a.dx *= a.dir; a.dz *= a.dir;
    const turn = Math.atan2(-a.dx,-a.dz)-a.yaw;
    a.yaw += Math.atan2(Math.sin(turn),Math.cos(turn))*Math.min(1,dt*10);
  }
  update(dt,p,mode) {
    const C = this.c, w = this.w;
    if (mode === 'plane') {
      for (const [o] of this.home) o.visible = false;
      this.actors.length = 0; this.origin = null;
      return;
    }
    dt = Math.min(dt,.1); this.time += dt;
    const first = !this.origin || dist(this.origin,p)>180;
    if (first || this.version!==w.version || dist(this.origin,p)>35) this.rebuild(p);
    this.actors = this.actors.filter(a=>dist(a,p)<(a.walk ? 109 : a.parked > 12 ? 48 : 147));
    if (first || this.time >= this.spawnAt) {
      this.actors = this.actors.filter(a=>w.atlas.border.inside(a.x,a.z));
      this.spawn(p,first); this.spawnAt = this.time+.8;
    }
    const me = {x:p.x,z:p.z,walk:mode==='foot',dx:Math.sin(p.yaw),dz:-Math.cos(p.yaw),v:p.speed || 0};
    // В матрицах инстансов Float32. Храним в них десятки метров,
    // иначе в восточном Памире при каждом шаге заметно дрожат ноги.
    const ox = this.origin.x, oz = this.origin.z;
    this.group.position.set(ox,0,oz);
    C.g.visible = true; C.begin();
    for (const o of this.people) o.count = 0;
    for (const a of this.actors) {
      this.step(a,dt,me);
      const x = a.x, z = a.z, h = w.ground(x,z);
      if (a.walk) {
        const o = a.id;
        if (o.count >= o.instanceMatrix.count) continue;
        mat.makeRotationY(a.yaw).setPosition(x-ox,h+(a.r.kind<12 ? .055 : -.03),z-oz);
        o.setMatrixAt(o.count,mat); o.geometry.attributes.ph.setX(o.count++,a.v ? a.ph : -1);
      } else {
        const slope = Math.atan2(w.ground(x+a.dx,z+a.dz)-w.ground(x-a.dx,z-a.dz),2);
        const bank = Math.atan2(w.ground(x-a.dz,z+a.dx)-w.ground(x+a.dz,z-a.dx),2);
        mat.makeRotationFromEuler(rot.set(slope,a.yaw,bank,'YXZ')).setPosition(x-ox,h+.012,z-oz);
        C.put(a.id,mat,a.tint,U.uNight.value>.12,a.brake,dist(p,a)<24);
        if (a.until>this.time && Math.floor(this.time/.38)%2) C.blink(a.id,mat,a.blink);
      }
    }
    C.end();
    for (const o of this.people) {
      o.visible = o.count>0; o.instanceMatrix.needsUpdate = o.geometry.attributes.ph.needsUpdate = true;
    }
  }
  dispose() {
    this.c.begin(); this.c.end(); this.c.see0 = this.see0;
    for (const [o,parent,visible] of this.home) {
      o.removeFromParent(); parent?.add(o); o.visible = visible;
      if (o.isInstancedMesh) o.count = 0;
    }
    this.group.removeFromParent();
    this.actors.length = 0;
  }
}
