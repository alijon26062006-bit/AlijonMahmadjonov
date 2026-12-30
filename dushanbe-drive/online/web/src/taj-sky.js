// Independent sky, weather, shadows and environment map. No calls to city.use(),
// city.clear() or city.update() and no geographical data written to the city.
import * as T from 'three';
import { U, World } from './world.js';
import { envOf } from './sky.js';
import { StreetLights } from './taj-lights.js';

export class Atmosphere {
  constructor(j) {
    this.j=j;
    const {app:a,scene}=j;
    this.old={};
    for(const [name,u] of Object.entries(U)) {
      this.old[name]={ref:u.value,copy:u.value?.isTexture?null:u.value?.clone?.()};
    }
    this.w=new World(a.r,scene,a.world.kit,a.q);
    this.lamps=new StreetLights(j);
    this.refresh();
  }
  refresh() {
    const {app:a,world}=this.j, w=this.w;
    this.profile=a.world.env;this.weather=a.weather();this.time=a.now();
    w.light(envOf(this.time,this.weather));
    world.weather=w.weather;
    U.uRefK.value=0;
  }
  draw(dt) {
    const {app:a,scene,cam,mode,car:c,key,p,world}=this.j,w=this.w;
    if(this.profile!==a.world.env || this.weather!==a.weather() || Math.abs(a.now()-this.time)>60000)this.refresh();
    U.uTime.value+=dt;
    const flight=mode==='plane',night=U.uNight.value;
    const lights=night>.25 || w.weather!=='clear' || w.env.vis<1500;
    const sn=Math.sin(c.yaw),cs=Math.cos(c.yaw);
    const on=mode==='car' && lights;
    this.j.cv.lamps(on,mode==='car'&&!!key.brake,c.rev);
    U.uHead.value=on?.5*(.35+.65*night):0;
    U.uHeadP.value.set(-sn*c.spec.L*.42,.75,-cs*c.spec.L*.42);
    U.uHeadD.value.set(-sn,Math.sin(c.gp||0)-.035,-cs).normalize();
    U.uTail.value.set(sn*c.spec.L*.5,.62,cs*c.spec.L*.5,mode==='car'?night*(key.brake?1.5:on?.6:0):0);
    U.uTailD.value.set(sn,0,cs);
    w.sky.dome.position.copy(cam.position);
    scene.fog.far=Math.min(flight?42000:15900,w.env.vis*(flight?2:.8));
    scene.fog.near=Math.min(flight?1500:270,scene.fog.far*.12);
    if(w.rain.visible || w.flakes.visible) {
      const q=w.rain.material.uniforms;
      q.px.value=a.h*a.pr;
      q.o.value.copy(cam.position);q.v.value.set(c.vx,0,c.vz);
    }
    const sun=w.sun;
    if(sun.castShadow) {
      const d=cam.getWorldDirection(new T.Vector3()),s=w.sr*2/sun.shadow.mapSize.x;
      const x=Math.round((cam.position.x+d.x*w.sr*.55)/s)*s;
      const z=Math.round((cam.position.z+d.z*w.sr*.55)/s)*s;
      sun.target.position.set(x,world.ground(p.x+x,p.z+z)+this.j.root.position.y,z);
      sun.shadow.normalBias=s*(.45+.95*Math.sqrt(Math.max(0,1-w.sd.y*w.sd.y)));
      sun.shadow.needsUpdate=true;
    }
    sun.position.copy(sun.target.position).addScaledVector(w.sd,200);
    this.lamps.update(dt);
    a.r.info.reset();
    a.post.render(scene,cam,{night:night>.6,exposure:night>.6?1.3:1.12-.24*U.uSnow.value,dt});
  }
  dispose() {
    this.lamps.dispose();
    const w=this.w;
    for(const obj of [w.sky.dome,w.sky.em,w.rain,w.flakes]) {
      obj.geometry.dispose();obj.material.dispose();
    }
    w.sun.shadow.dispose();w.sky.rt?.dispose();w.sky.pm.dispose();
    w.glowMat.dispose();w.lrt.dispose();
    for(const [name,{ref,copy}] of Object.entries(this.old)) {
      U[name].value=ref;
      if(copy)ref.copy(copy);
    }
  }
}
