// National and city rooms use the authenticated lobby connection.
import { Network } from './taj-network.js';
import * as T from 'three';
import { mapResponse } from './cache.js';
import { Adaptive } from './taj-adaptive.js';
import { Radar } from './taj-radar.js';
import { Atmosphere } from './taj-sky.js';
import { Drive } from './drive.js';
import { CarView, carModel, PAINTS, CARS } from './cars.js';
import { Fleet } from './aircraft.js';
import { Atlas, airports, parked, fly, clamp, dist } from './taj-data.js';
import { Picker } from './taj-map.js';
import { Landscape, landmarks } from './taj-scene.js';
import { LocalTraffic } from './taj-traffic.js';

const markup=`
<div class="tj-load"><strong>Загружаю карту Таджикистана…</strong><button data-act="retry" hidden>Повторить</button><button data-act="exit">В лобби</button></div>
<div class="tj-map" hidden>
  <div class="tj-geo">
    <div class="tj-heading"><strong>Онлайн</strong><div class="tj-scope" role="group" aria-label="Сетевой мир"><button data-scope="city">По городам</button><button data-scope="country">Весь Таджикистан</button></div><button class="tj-close">Назад</button></div>
    <div class="tj-body"><canvas class="tj-atlas" width="1600" height="1080" aria-label="Карта Таджикистана"></canvas></div>
    <div class="tj-info-row"><div><strong class="tj-name"></strong><small class="tj-info"></small></div><button class="tj-go primary"></button></div>
    <small class="tj-credit"><a href="about.html#tajikistan" target="_blank" rel="noopener">© Участники OpenStreetMap · ODbL · Copernicus DEM GLO-90</a> · Высоты зданий оценочные</small>
  </div>
  <div class="tj-side">
    <input type="search" class="tj-search" placeholder="Город, село, место…" aria-label="Поиск по Таджикистану" maxlength="80" autocomplete="off">
    <div class="tj-tabs"><button data-cat="towns">Города</button><button data-cat="sites">Что увидеть</button><button data-cat="ports">Аэропорты</button><button data-cat="other">Сёла и природа</button></div>
    <div class="tj-list"></div>
  </div>
</div>
<div class="tj-hud" hidden>
  <div class="tj-head"><button data-act="map" class="tj-radar"><canvas width="344" height="180"></canvas><small></small></button>
    <div class="tj-instr"><div><b>0</b> км/ч</div><small></small></div>
    <div class="tj-buttons"><button class="tj-chat-toggle">Чат</button><button data-act="time" hidden>×1</button><button data-act="change"></button><button data-act="rescue">На дорогу</button><button data-act="exit">В лобби</button></div>
  </div>
  <div class="tj-online"></div>
  <form class="tj-chat" hidden><div class="tj-log" aria-live="polite"></div><input maxlength="90" placeholder="Сообщение в комнате" autocomplete="off" aria-label="Сообщение"><button type="submit" class="primary">Отправить</button></form>
  <div class="tj-msg" hidden></div>
  <div class="tj-pads"><div><button class="tj-sidekey" data-hold="left">‹</button><button class="tj-sidekey" data-hold="right">›</button></div>
    <div class="tj-pitch"><button data-hold="up">Набор ↑</button><button data-hold="down">Снижение ↓</button></div>
    <div><button data-hold="brake">Тормоз</button><button data-hold="gas">Газ</button></div>
  </div>
</div>`;

async function section(name) {
  const url='map_tj/'+name+'.bin';
  let error;
  for(let n=0;n<3;n++) {
    // AbortSignal.timeout is missing on older mobile browsers.
    const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),25000);
    try {
      const response=await mapResponse(url,{signal:controller.signal});
      if(!response.ok)throw Error(name+' · HTTP '+response.status);
      return await response.arrayBuffer();
    } catch(e) {
      error=e;
    } finally {clearTimeout(timeout);}
    if(n<2) await new Promise(ok=>setTimeout(ok,450*3**n));
  }
  throw error;
}
const held=['up','down','gas','brake','left','right','hand'];
const keys={KeyW:'gas',ArrowUp:'gas',KeyS:'brake',ArrowDown:'brake',KeyA:'left',ArrowLeft:'left',KeyD:'right',ArrowRight:'right',KeyR:'up',KeyF:'down',Space:'hand'};
function offset(p,f,r) {
  return {x:p.x+Math.sin(p.yaw)*f+Math.cos(p.yaw)*r,z:p.z-Math.cos(p.yaw)*f+Math.sin(p.yaw)*r,yaw:p.yaw};
}

class Journey {
  constructor(app) {
    this.app=app;
    const el=this.el=document.createElement('div');
    el.id='tj';el.innerHTML=markup;document.querySelector('#app').append(el);
    this.$=s=>el.querySelector(s);
    this.panel=this.$('.tj-map');this.loading=this.$('.tj-load');this.hud=this.$('.tj-hud');
    this.abort=new AbortController();this.view=0;this.tilt=0;this.rate=1;
    this.notify=(message,duration=4500)=>{
      const m=this.$('.tj-msg');m.textContent=message;m.hidden=false;
      clearTimeout(this.message);this.message=setTimeout(()=>m.hidden=true,duration);
    };
    this.key={};this.link=new Network(this);this.controls();this.init();
  }
  async init() {
    try {
      const [bin,h]=await Promise.all([section('atlas'),section('h')]);
      if(this.done)return;
      const atlas=this.atlas=new Atlas(JSON.parse(new TextDecoder().decode(bin)),h,section);
      atlas.fields=airports(atlas);
      this.picker=new Picker(this.panel,atlas,landmarks,p=>this.start(p),()=>this.running?this.screen(this.hud):this.close());
      this.picker.rot=this.app.rot;this.link.counts();
      this.screen(this.panel);
      if(this.app.reg.map==='map_airport') {
        this.picker.tab='ports';this.picker.filter(true);
      }
    } catch(e) {this.fail(e,()=>this.init())}
  }
  fail(e,retry) {
    if(this.done)return;
    console.warn('Карта Таджикистана',e);
    this.screen(this.loading);
    this.loading.querySelector('strong').textContent='Не удалось загрузить участок. Проверьте соединение.';
    const btn=this.$('[data-act=retry]');btn.hidden=false;
    this.retry=()=>{btn.hidden=true;retry()};
  }
  screen(element) {
    this.clear();this.link.chat.hidden=true;
    for(const p of [this.panel,this.loading,this.hud])p.hidden=p!==element;
  }
  clear() {
    for(const k of held)this.key[k]=0;
    this.el.querySelectorAll('[data-hold]').forEach(b=>b.classList.remove('on'));
    this.drag=null;
  }
  controls() {
    const actions={
      exit:()=>this.close(), map:()=>this.map(), retry:()=>this.retry?.(),
      change:()=>this.change(), rescue:()=>this.rescue(),
      time:()=>{this.rate=this.rate===1?4:this.rate===4?12:1}
    };
    for(const b of this.el.querySelectorAll('[data-act]'))b.onclick=actions[b.dataset.act];
    for(const b of this.el.querySelectorAll('[data-hold]')) {
      const toggle=on=>{this.key[b.dataset.hold]=+on;b.classList.toggle('on',on)};
      b.onpointerdown=e=>{b.setPointerCapture(e.pointerId);toggle(true)};
      b.onpointerup=b.onpointercancel=b.onlostpointercapture=()=>toggle(false);
    }
    const opts={signal:this.abort.signal,capture:true};
    addEventListener('blur',()=>this.clear(),opts);
    addEventListener('keydown',e=>{
      if(e.code==='Escape') {
        e.stopImmediatePropagation();
        if(!this.link.chat.hidden) {this.link.chat.hidden=true;this.link.chat.querySelector('input').blur();return}
        if(!this.hud.hidden)this.map();else if(this.running&&this.loading.hidden)this.screen(this.hud);else this.close();
        return;
      }
      if(e.target.tagName==='INPUT' || this.hud.hidden)return;
      if(e.code==='Enter') {e.stopImmediatePropagation();e.preventDefault();this.$('.tj-chat-toggle').click();return}
      if(!keys[e.code] && !['KeyE','KeyM','KeyT','KeyX'].includes(e.code))return;
      e.stopImmediatePropagation();e.preventDefault();
      if(keys[e.code])this.key[keys[e.code]]=1;
      else if(!e.repeat)({KeyE:actions.change,KeyM:actions.map,KeyT:actions.time,KeyX:actions.rescue})[e.code]();
    },opts);
    addEventListener('keyup',e=>{if(keys[e.code])this.key[keys[e.code]]=0},opts);
    this.hud.onpointerdown=e=>{
      if(e.target!==this.hud)return;
      this.hud.setPointerCapture(e.pointerId); this.drag=[e.pointerId,e.clientX,e.clientY,this.view,this.tilt];
    };
    this.hud.onpointermove=e=>{
      if(this.drag?.[0]!==e.pointerId)return;
      const d=this.drag,x=e.clientX-d[1],y=e.clientY-d[2];
      this.view=d[3]+(this.app.rot?y:x)*.009;
      this.tilt=clamp(d[4]+(this.app.rot?-x:y)*.006,-.15,.7);
    };
    this.hud.onlostpointercapture=e=>{if(e.pointerId===this.drag?.[0])this.drag=null};
  }
  map() {
    this.screen(this.panel);this.picker.rot=this.app.rot;this.picker.pos=this.running?this.p:null;
    this.picker.peers=this.peers?.players;
    this.picker.paint();this.link.counts();this.link.tick();
  }
  async start(site) {
    const a=this.app,atlas=this.atlas,room=this.picker.room(site);
    this.release();
    this.loading.querySelector('strong').textContent='Загружаю окрестности · '+site.name;
    this.screen(this.loading);
    const air=site.kind===9;
    try {
      a.checkCLS();
      const carId=a.save.car, original=CARS.find(c=>c.id===carId);
      const spec=a.spec.id===carId?a.spec:original;
      const [model]=await Promise.all([carModel(carId),atlas.around(site.x,site.z,3400)]);
      if(this.done || a.save.car!==carId)return this.close();
      for (const field of atlas.fields) if(dist(field,site)<13000) {
        field.h=atlas.height(field.x+field.dx*field.length/2,field.z+field.dz*field.length/2);
      }
      const anchor=air?null:atlas.nearest(site.x,site.z,1550);
      const loc=anchor || (site.a!=null && Math.hypot(site.a-site.x,site.b-site.z)<4000?{x:site.a,z:site.b,yaw:site.yaw}:null);
      const spawn=loc || {x:site.x,z:site.z,yaw:0};
      await atlas.around(spawn.x,spawn.z);
      if(this.done)return;
      const scene=this.scene=new T.Scene(), root=this.root=new T.Group();
      scene.add(root);
      this.cam=new T.PerspectiveCamera(57,a.w/a.h,.17,57000);
      this.world=new Landscape(atlas,root,a.world.kit,a.q<2);
      this.atmosphere=new Atmosphere(this);
      this.cv=new CarView(carId,model,PAINTS[a.paintOf(carId)][1],a.save.plate,false);
      this.car=new Drive(spec,this.world);
      root.add(this.cv.root);a.ava.stand(root);
      this.sky=new Fleet('small',1);root.add(this.sky.g);
      this.site=site;
      this.field=air?site:atlas.fields.find(f=>dist(f,spawn)<2900);
      this.plane=this.field?parked(this.field):null;
      const c=air?offset(this.plane,-15,-12):spawn;
      this.car.reset(c.x,c.z,-c.yaw);
      this.foot=air?offset(this.plane,1,-4):{...spawn};
      this.traffic=new LocalTraffic(a,root,this.world);
      this.running=true;this.relay=0;this.busy=false;this.clock=0;this.view=this.tilt=0;
      this.setMode(air||!loc?'foot':'car');
      if(!await this.world.warmup(this.p,this.abort.signal) || this.done)return;
      this.adaptive=new Adaptive(this);
      if(site.kind===8) {
        this.view=Math.atan2(site.x-this.p.x,this.p.z-site.z)-this.p.yaw;
        this.tilt=-.12;
      }
      this.link.join(room,air?'Подойдите к самолёту и нажмите «В кабину» или E':
        !loc?'В этом месте нет дороги рядом. Вы начали пешком.':
        'WASD · E — выйти из машины · M — карта · Enter — чат');
    } catch(e) {this.release();this.fail(e,()=>this.start(site))}
  }
  // When friends select the same entry point, spawn behind the first player.
  space(peers) {
    if(!peers.length)return;
    const car=this.mode==='car',gap=car?6.5:1.6;
    const free=q=>peers.every(({s})=>Math.hypot(s[0]-q.x,s[1]-q.z)>gap-.5);
    if(free(this.p))return;
    for(let i=1;i<=24;i++) {
      const q=offset(this.p,-Math.ceil(i/2)*gap*(i%2?1:-1),0);
      const loc=car?this.atlas.nearest(q.x,q.z,35):q;
      if(!loc || !free(loc) || !this.atlas.border.allows(this.p.x,this.p.z,loc.x,loc.z))continue;
      if(car) {
        if(Math.cos(loc.yaw-this.p.yaw)<0)loc.yaw+=Math.PI;
        this.car.reset(loc.x,loc.z,-loc.yaw);
      } else this.foot=loc;
      this.setMode(this.mode);return;
    }
  }
  setMode(mode) {
    this.mode=mode;this.clear();this.view=0;this.tilt=0;this.rate=1;
    this.p=mode==='car'?{x:this.car.x,z:this.car.z,yaw:-this.car.yaw,speed:0}:mode==='foot'?this.foot:this.plane;
    this.app.ava.root.visible=mode==='foot';
    this.$('.tj-pitch').hidden=mode!=='plane';
    this.$('[data-act=rescue]').textContent=mode==='plane'?'На полосу':'На дорогу';
    this.$('[data-act=time]').hidden=mode!=='plane';
    this.$('[data-hold=brake]').textContent=mode==='foot'?'Назад':mode==='plane'?'Тяга −':'Тормоз';
    this.$('[data-hold=gas]').textContent=mode==='foot'?'Вперёд':mode==='plane'?'Тяга +':'Газ';
    this.lastHud=-1;
  }
  change() {
    if (this.mode==='car' || this.mode==='plane') {
      if (this.p.speed>1 || this.p.air) return this.notify('Сначала остановитесь');
      const plane=this.mode==='plane';
      const q=offset(this.p,plane?1:0,plane?-4:-1.85);
      if(!this.atlas.border.allows(this.p.x,this.p.z,q.x,q.z))return this.notify('Слишком близко к границе');
      this.foot=q;this.setMode('foot');
    } else if(this.plane && dist(this.p,this.plane)<9) {
      this.setMode('plane');
      this.notify('Держите «Тяга +». После 116 км/ч нажмите «Набор ↑». Клавиши W и R.',10500);
    } else if(dist(this.p,this.car)<5.5) this.setMode('car');
    else this.notify('Подойдите ближе к машине или самолёту');
  }
  rescue() {
    if(this.mode==='plane') {
      this.plane=parked(this.field);this.setMode('plane');
      this.atlas.around(this.p.x,this.p.z).catch(()=>this.notify('Повторная загрузка карты…'));
    } else {
      const point=this.atlas.nearest(this.p.x,this.p.z,1200);
      if(!point)return this.map();
      this.car.reset(point.x,point.z,-point.yaw);this.setMode('car');
    }
    this.notify('Возвращение · '+this.site.name);
  }
  step(dt) {
    const p=this.p, key=this.key, atlas=this.atlas, world=this.world;
    if(this.site.kind===8 && (key.gas||key.brake) && !this.drag) {
      this.view=Math.atan2(Math.sin(this.view),Math.cos(this.view))*Math.exp(-dt*3);
      this.tilt*=Math.exp(-dt*3);
    }
    const alt=this.mode==='plane'?Math.max(0,p.y-atlas.ground(p.x,p.z)):0;
    this.clock+=dt;
    if(this.clock>=this.relay && !this.busy) {
      this.relay=this.clock+.85;this.busy=true;
      atlas.around(p.x,p.z,alt>750?5300:2600,alt>750).catch(()=>{
        this.notify('Повторяю загрузку карты…');this.relay=this.clock+2;
      }).finally(()=>{this.busy=false});
    }
    world.update(p,alt);
    if(!atlas.ready(p.x,p.z,alt>750))return;
    if(this.mode!=='plane' && !world.ready(p.x,p.z))return;
    if(this.mode==='plane') {
      const rate=alt>300?this.rate:1;
      for(let i=0;i<rate;i++)if(!fly(p,key,dt,atlas,this.notify))break;
      if(alt<300)this.rate=1;
      if(!p.air && p.speed>32 && !key.up && this.clock-(this.hint||0)>2) {
        this.notify('Нажмите «Набор ↑» или R для взлёта');this.hint=this.clock;
      }
      if(!p.air && p.speed<4) {
        const r=atlas.fields.find(q=>dist(p,q)<q.length+140);
        if(r)this.field=r;
      }
    } else if(this.mode==='car') {
      const c=this.car;
      c.update(dt,{gas:key.gas,brake:key.brake,steer:key.left-key.right,hand:key.hand,boost:0});
      if(!atlas.border.allows(p.x,p.z,c.x,c.z)||!atlas.ready(c.x,c.z)) {
        c.reset(p.x,p.z,-p.yaw);this.notify('Край доступного участка');
      }
      p.x=c.x;p.z=c.z;p.yaw=-c.yaw;p.speed=c.speed;
      this.cv.signal(key.left && this.clock%1<.5,key.right && this.clock%1<.5);
    } else {
      p.yaw+=(key.right-key.left)*dt*2.32;
      const speed=key.gas*4.25-key.brake*2.1;
      const next=offset(p,speed*dt,0);
      let blocked=false;
      world.around(next.x,next.z,([x,z,u,v])=>{
        const dx=u-x,dz=v-z;
        const t=clamp(((next.x-x)*dx+(next.z-z)*dz)/(dx*dx+dz*dz||1),0,1);
        if(Math.hypot(next.x-x-t*dx,next.z-z-t*dz)<.25)blocked=true;
      });
      if(!blocked && atlas.border.allows(p.x,p.z,next.x,next.z) && atlas.ready(next.x,next.z))Object.assign(p,next);
      p.speed=blocked?0:Math.abs(speed);
      this.app.ava.update(dt,p.speed);
      if(!this.plane || dist(p,this.plane)>3500) {
        const r=atlas.fields.find(q=>dist(p,q)<3000);
        if(r) {this.plane=parked(r);this.field=r;}
      }
    }
    this.traffic.update(dt,p,this.mode);
  }
  instrument() {
    const p=this.p, plane=this.mode==='plane',foot=this.mode==='foot';
    this.$('.tj-instr b').textContent=Math.round((p.speed||0)*3.6);
    this.$('.tj-instr small').textContent=plane?'Высота '+Math.round(p.y)+' м · Тяга '+Math.round(p.throttle*100)+'%':
      foot?'Пешком · '+Math.round(this.world.ground(p.x,p.z))+' м':(this.car.rev?'R':'D'+this.car.gear)+' · '+Math.round(this.car.travel/10)/100+' км';
    this.$('[data-act=change]').textContent=plane?'Выйти':!foot?'Выйти':this.plane&&dist(p,this.plane)<9?'В кабину':'В машину';
    const time=this.$('[data-act=time]');
    time.textContent='×'+this.rate;
    time.hidden=!plane || p.y-this.atlas.ground(p.x,p.z)<300;
    const canvas=this.$('.tj-radar canvas'),g=canvas.getContext('2d');
    const radar=this.radar ||= new Radar(canvas);
    g.fillStyle='#163342';g.fillRect(0,0,344,180);g.save();g.translate(172,90);
    if(plane) {
      g.drawImage(this.picker.base,-p.x/1000,-p.z/1000,800,540);
      g.fillStyle='#ffe88a';g.font='20px system-ui';
      for(const r of this.atlas.fields)g.fillText('✈',(r.x-p.x)/1000,(r.z-p.z)/1000);
    } else {
      radar.roads(g,this.world,p);
      g.scale(.66,.66);g.translate(-p.x,-p.z);g.lineCap='round';
      g.fillStyle='#ffb05c';g.beginPath();g.arc(this.site.x,this.site.z,10,0,Math.PI*2);g.fill();
      if(this.plane) {g.fillStyle='white';g.font='32px system-ui';g.fillText('✈',this.plane.x,this.plane.z);}
    }
    g.restore();g.save();g.translate(172,90);
    for (const remote of this.peers.players.values()) {
      const scale=plane?.001:.66;
      g.fillStyle='#50efff';g.strokeStyle='#0e2033';g.lineWidth=2;
      g.beginPath();g.arc((remote.x-p.x)*scale,(remote.z-p.z)*scale,7,0,Math.PI*2);g.fill();g.stroke();
    }
    g.rotate(p.yaw);
    g.beginPath();g.moveTo(0,-16);g.lineTo(11,13);g.lineTo(0,8);g.lineTo(-11,13);g.closePath();
    g.lineWidth=3;g.strokeStyle='#152531';g.stroke();g.fillStyle='#d3ff61';g.fill();g.restore();
    const label=this.$('.tj-radar small'),title='Карта · '+radar.nearest(this.atlas.places,p,this.site.name);
    if (label.textContent!==title) label.textContent=title;
  }
  draw(dt=1/60) {
    const {app:a,p,world,mode,cam,plane}=this, flying=mode==='plane',walk=mode==='foot';
    const y=flying?p.y:walk?world.ground(p.x,p.z):this.car.y;
    const av=a.ava.root;
    this.car.pose(this.cv);
    this.root.position.set(-p.x,-y,-p.z);
    if(walk) {av.position.set(p.x,y,p.z);av.rotation.y=-p.yaw;}
    this.sky.begin();
    if(plane && dist(plane,p)<8000) {
      const matrix=new T.Matrix4().makeRotationFromEuler(new T.Euler(plane.pitch,-plane.yaw,-plane.bank,'YXZ'));
      matrix.setPosition(plane.x,plane.y,plane.z);this.sky.add(matrix,new T.Color(0x29749a),true,plane.spin);
    }
    this.sky.end();
    const yaw=p.yaw+this.view,d=flying?35:walk?4.3:this.car.spec.L*1.57;
    const x=-Math.sin(yaw)*d,z=Math.cos(yaw)*d;
    const h=(flying?11:walk?2.28:2.8)+d*this.tilt;
    cam.position.set(x,Math.max(h,world.ground(p.x+x,p.z+z)-y+1.2),z);
    cam.lookAt(Math.sin(yaw)*(flying?16:2),flying?1+plane.pitch*17:walk?1.24:.88,-Math.cos(yaw)*(flying?16:2));
    cam.aspect=a.w/a.h;cam.near=flying?.6:.15;cam.far=flying?68000:35000;cam.updateProjectionMatrix();this.peers.update(dt);
    this.atmosphere.draw(dt);
    if(this.clock-this.lastHud>.12) {this.instrument();this.lastHud=this.clock;}
  }
  frame(dt,raw=dt) {
    if(this.app.save.car!==this.cv?.id && this.running)return this.close();
    if(!this.hud.hidden && this.running && this.link.online) {this.step(dt);this.link.tick();this.adaptive?.update(raw);this.draw(dt);}
  }
  release() {
    this.running=false;this.link.leave();
    this.adaptive?.dispose();this.adaptive=null;
    this.atmosphere?.dispose();this.atmosphere=null;
    this.traffic?.dispose();this.traffic=null;
    this.world?.dispose();this.world=null;
    this.cv?.dispose();this.cv=null;
    this.app.ava.stand(this.app.scene);
    if(this.sky) {
      const mats=new Set();
      this.sky.g.traverse(o=>{if(o.isMesh){o.dispose?.();o.geometry.dispose();mats.add(o.material)}});
      for(const m of mats){m.map?.dispose();m.dispose()}
      this.sky=null;
    }
  }
  close() {
    if(this.done)return;
    this.done=true;this.abort.abort();clearTimeout(this.message);
    this.release();this.el.remove();this.app.journey=null;
    this.app.light();this.app.ui.m.style.visibility='';this.app.ui.home();
  }
}
export function explore(app) {
  if(app.journey || !app.ready || app.state!=='menu')return;
  app.ui.m.style.visibility='hidden';
  app.journey=new Journey(app);
}
