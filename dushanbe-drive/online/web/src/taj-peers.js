// Сетевая поездка. Координаты players — в метрах карты, преобразование
// в локальные координаты камеры выполняется только при отрисовке.
import * as T from 'three';
import { CARS, PAINTS, CarView, carModel } from './cars.js';
import { Avatar, FACES } from './cast.js';
import { Fleet, SMALL } from './aircraft.js';
import { clamp } from './taj-data.js';

const wrap = a => Math.atan2(Math.sin(a),Math.cos(a));
const MAX_NEAR=32; // NEAR_LIMIT в server-rs/src/world/taj.rs
const ranges = [480,180,5400], labelRanges = [155,92,1800];
const mix = (a,b,k) => a + (b-a)*k;
const pos = new T.Vector3(), pose = new T.Matrix4(), rot = new T.Euler();
const valid = s => Array.isArray(s) && s.length === 8 && s.every(Number.isFinite)
  && (s[5]===0 || s[5]===1 || s[5]===2);

function push(p,s,t) {
  const prev = p.samples.at(-1);
  // Выход из транспорта и перенос через карту не интерполируем.
  if (!prev || prev.s[5]!==s[5] || t-prev.t>1 ||
      Math.hypot(s[0]-prev.s[0],s[1]-prev.s[1]) > (s[5]===2 ? 850 : 50)) {
    p.samples.length = 0;
    p.x=s[0]; p.z=s[1]; p.y=s[2]; p.yaw=s[3]; p.mode=s[5];
    p.steer = 0; p.overlap = null;
  } else if (prev.t === t) p.samples.pop();
  p.samples.push({t,s});
  if (p.samples.length>8) p.samples.shift();
}

function sample(p,t) {
  // При 10 кадрах/с держим чуть больше одного пакета. На потерянном
  // пакете коротко продолжаем движение по предыдущему отрезку.
  const b=p.samples, now=t-.135;
  while (b.length>2 && b[1].t<now) b.shift();
  const a=b[0], c=b[1]||a, duration=c.t-a.t;
  const k=duration>0 ? Math.min(2,clamp(now-a.t,0,duration+.14)/duration) : 0;
  const u=a.s,v=c.s,h=Math.min(1,k);
  const prevYaw=p.yaw, oldX=p.x, oldZ=p.z;
  p.x=mix(u[0],v[0],k); p.z=mix(u[1],v[1],k); p.y=mix(u[2],v[2],k);
  p.yaw=u[3]+wrap(v[3]-u[3])*h;
  p.speed=now-c.t>.25 ? 0 : mix(u[4],v[4],h);
  p.pitch=mix(u[6],v[6],h); p.bank=mix(u[7],v[7],h);
  p.forward=(p.x-oldX)*Math.sin(p.yaw)-(p.z-oldZ)*Math.cos(p.yaw);
  const angle=wrap(p.yaw-prevYaw);
  p.steering=Math.abs(p.forward)>.002 ? clamp(-Math.atan(2.7*angle/p.forward),-.57,.57) : 0;
  p.brake=duration>0 && (u[4]-v[4])/duration>1.3 && now-c.t<.35;
}

function makeTag(layer,name) {
  const tag=document.createElement('span');
  tag.className='tj-peer';
  tag.textContent=name;
  tag.hidden=true;
  tag.style.cssText='position:absolute;top:0;left:0;box-sizing:border-box;max-width:152px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;unicode-bidi:isolate;color:#fff;background:#10202ee6;border:1px solid #a6e9f4a8;border-radius:7px;padding:3px 8px;font:650 12px/15px system-ui,sans-serif;text-shadow:0 1px 1px #000';
  layer.append(tag);
  return tag;
}

export class Peers {
  constructor(journey) {
    this.j=journey;
    this.players=new Map();
    this.t=0;
    this.layer=document.createElement('div');
    this.layer.style.cssText='position:absolute;inset:0;overflow:hidden;pointer-events:none;user-select:none';
    (journey.hud || journey.el).prepend(this.layer);
  }
  add(peer) {
    if (this.closed || !peer || peer.id==null || !valid(peer.s)) return;
    const {id}=peer;
    const car=CARS.find(c=>c.id===peer.c) || CARS[0];
    const color=PAINTS[Number.isInteger(peer.p) ? peer.p : 0]?.[1] || PAINTS[0][1];
    const look=typeof peer.a==='string' && /^[mf][1-4](?:\.\d{1,2}){0,11}$/.test(peer.a)
      && FACES.some(([id])=>id===peer.a.split('.')[0]) ? peer.a : FACES[0][0];
    const n=String(peer.n || 'Игрок').slice(0,48).replace(/[\x00-\x1f\u202a-\u202e\u2066-\u2069]/g,'');
    const old=this.players.get(id);
    if (old && old.look===look && old.car===car && old.color===color) {
      old.tag.textContent=old.n=n; push(old,peer.s,this.t);
      return;
    }
    if (old) this.drop(id);
    const p={id,n,car,color,look,samples:[],spin:0,prop:0,tag:makeTag(this.layer,n),tint:new T.Color(color)};
    push(p,peer.s,this.t);
    this.players.set(id,p);
  }
  frames(rows) {
    if (!Array.isArray(rows)) return;
    for (const row of rows) {
      if (!Array.isArray(row)) continue;
      const p=this.players.get(row[0]);
      if (!p) continue;
      const s=row.slice(1);
      if (valid(s)) push(p,s,this.t);
    }
  }
  drop(id) {
    const p=this.players.get(id);
    if (!p) return;
    this.players.delete(id);
    p.tag.remove();
    this.unload(p);
  }
  unload(p) {
    p.avatar?.dispose();
    p.avatar=null;
    if (p.view) {
      // Плашки номера и тень принадлежат экземпляру. Кузов и колёса общие.
      for (const [plate] of p.view.pls || []) plate.geometry.dispose();
      p.view.blob.geometry.dispose();
      p.view.dispose();
      p.view=null; p.loading=false;
    }
  }
  async loadCar(p) {
    p.loading=true;
    try {
      const model=await carModel(p.car.id);
      if (this.players.get(p.id)!==p) return;
      const v=p.view=new CarView(p.car.id,model,p.color,null,this.j.world.low || this.players.size>7);
      v.root.visible=false;
      this.j.root.add(v.root);
    } catch (e) { console.warn('Машина игрока',p.car.id,e); }
  }
  drive(p,dt) {
    if (!p.view) { if (!p.loading) this.loadCar(p); return; }
    const v=p.view;
    v.root.visible=true;
    v.root.position.set(p.rx,p.ry,p.rz);
    let pitch=p.pitch, roll=-p.bank;
    if (!pitch && !roll) {
      const sn=Math.sin(p.yaw),cs=Math.cos(p.yaw);
      const h=(a,b)=>this.j.world.ground(p.rx+sn*a+cs*b,p.rz-cs*a+sn*b);
      pitch=Math.atan2(h(1,0)-h(-1,0),2);
      roll=Math.atan2(h(0,1)-h(0,-1),2);
    }
    v.root.rotation.set(pitch,-p.yaw,roll,'YXZ');
    p.spin-=p.forward;
    p.steer=mix(p.steer,p.steering,1-Math.exp(-dt*11));
    for (let i=0;i<v.wheels.length;i++) {
      const w=v.wheels[i];
      w.spin.rotation.x=p.spin/w.radius;
      if (i<2) w.hub.rotation.y=p.steer;
    }
    v.turn(p.steer*14); v.lamps(false,p.brake,p.forward<-.005);
    if (Math.abs(p.steer)>.09 || v.sig) {
      const blink=Math.floor(this.t/.38)%2;
      v.signal(blink && p.steer>.09,blink && p.steer<-.09);
    }
  }
  walk(p,dt) {
    if (!p.avatar) {
      p.avatar=new Avatar(p.look);
      p.avatar.stand(this.j.root);
      p.avatar.ready.catch(e=>console.warn('Персонаж игрока',e));
    }
    const a=p.avatar;
    a.root.visible=true;
    a.root.position.set(p.rx,p.ry,p.rz); a.root.rotation.y=-p.yaw;
    a.update(dt,Math.abs(p.speed));
  }
  fly(p,dt) {
    if (!this.sky) {
      this.sky=new Fleet('small',MAX_NEAR);
      this.j.root.add(this.sky.g);
      this.sky.begin();
    }
    const sky=this.sky;
    if (sky.n>=sky.body.instanceMatrix.count) return;
    sky.g.position.set(this.j.p.x,0,this.j.p.z);
    pose.makeRotationFromEuler(rot.set(p.pitch,-p.yaw,-p.bank,'YXZ'));
    pose.setPosition(p.rx-this.j.p.x,p.ry,p.rz-this.j.p.z);
    p.prop+=dt*(4+Math.min(105,p.speed));
    sky.add(pose,p.tint,true,p.prop);
  }
  label(p,slots,width,height) {
    const j=this.j, lift=[p.car.h+.6,2.15,SMALL.H+1.5][p.mode];
    pos.set(p.rx,p.ry+lift,p.rz).add(j.root.position).project(j.cam);
    if (pos.z>1 || pos.z< -1 || Math.abs(pos.x)>1 || Math.abs(pos.y)>1) return;
    const x=clamp((1+pos.x)*width/2,78,width-78);
    let y=(1-pos.y)*height/2;
    for (const other of slots) if (Math.abs(other.x-x)<148 && Math.abs(other.y-y)<26) y=other.y-26;
    if (y<24) return;
    slots.push({x,y});
    p.tag.style.transform='translate('+Math.round(x)+'px,'+Math.round(y)+'px) translate(-50%,-100%)';
    p.tag.hidden=false;
  }
  update(dt) {
    if (this.closed) return;
    dt=Number.isFinite(dt) ? clamp(dt,0,.25) : 1/60;
    this.t+=dt;
    const {p:me,cam,root,world,app}=this.j;
    this.sky?.begin();
    const tags=[], nearby=[];
    cam.updateMatrixWorld();
    for (const p of this.players.values()) {
      sample(p,this.t);
      const d=p.distance=Math.hypot(p.x-me.x,p.z-me.z,p.y+root.position.y);
      p.tag.hidden=true;
      if (p.view) p.view.root.visible=false;
      if (p.avatar) p.avatar.root.visible=false;
      if (d<=ranges[p.mode]) nearby.push(p);
      else if (this.t-p.shown>20 && (p.avatar || p.view)) this.unload(p);
    }
    // Дальние координаты остаются в players для карты всей страны.
    // В плотной толпе в первую очередь отрисовываем ближайших к камере.
    nearby.sort((a,b)=>a.distance-b.distance);
    for (let i=0;i<Math.min(MAX_NEAR,nearby.length);i++) {
      const p=nearby[i], d=p.distance;
      p.shown=this.t;
      p.rx=p.x; p.ry=p.y; p.rz=p.z;
      // Совпадение точек старта. Разводим только изображение, сохраняя
      // реальные координаты игроков для мини-карты и сетевых кадров.
      const gap=[2.9,1.35,19][p.mode];
      if (p.overlap===null) {
        p.overlap=d<Math.min(1.25,gap*.65);
        if (p.overlap) {
          const used=new Set([...this.players.values()].filter(q=>q!==p && q.overlap).map(q=>q.slot));
          p.slot=0;
          while (used.has(p.slot)) p.slot++;
          p.startYaw=me.yaw;
        }
      }
      if (p.overlap && d>=gap*1.6) p.overlap=false;
      if (p.overlap) {
        const i=p.slot, k=clamp((gap*1.6-d)/gap,0,1);
        const side=(i%2 ? 1 : -1)*gap*k, ahead=Math.floor(i/2)*gap*2*k;
        const sn=Math.sin(p.startYaw), cs=Math.cos(p.startYaw);
        p.rx+=cs*side+sn*ahead; p.rz+=sn*side-cs*ahead;
        if (p.mode!==2) p.ry+=world.ground(p.rx,p.rz)-world.ground(p.x,p.z);
      }
      if (p.mode===0) this.drive(p,dt);
      else if (p.mode===1) this.walk(p,dt);
      else this.fly(p,dt);
      if (d<labelRanges[p.mode]) this.label(p,tags,app.w,app.h);
    }
    this.sky?.end();
  }
  dispose() {
    this.closed=true;
    for (const id of this.players.keys()) this.drop(id);
    this.layer.remove();
    if (this.sky) {
      this.sky.g.removeFromParent();
      const mat=this.sky.body.material;
      for (const mesh of this.sky.g.children) { mesh.geometry.dispose(); mesh.dispose(); }
      mat.map?.dispose(); mat.dispose();
      this.sky=null;
    }
  }
}
