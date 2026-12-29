// Столбы расставляются по бордюрам загруженных улиц. Это расчётные места,
// реальные опоры освещения в национальных тайлах пока не размечены.
import * as T from 'three';
import { U, World, lampPost } from './world.js';
import { Beams } from './light.js';
import { clamp } from './taj-data.js';

const matrix=new T.Matrix4(), scale=new T.Vector3();
const SIZE=640; // ширина проекции World.lampMap в метрах
const townRadius=[4100,1800,820,400];

function candidates(cell) {
  const list=[];
  for (const {kind,flags,width,p} of cell.paths) {
    if (kind>7 || flags&30 || width<3) continue;
    const s=kind<=5 ? 1 : .8;
    const wide=width>=10, step=wide ? 19 : s===1 ? 34 : 29;
    const offset=width*.5+(kind>=3 ? .32 : .7);
    // Не сбрасываем шаг на каждой точке криволинейной улицы.
    let next=12, side=1;
    for (let i=2;i<p.length;i+=2) {
      const x=p[i-2], z=p[i-1], dx=p[i]-x, dz=p[i+1]-z;
      const len=Math.hypot(dx,dz);
      if (!len) continue;
      const nx=-dz/len, nz=dx/len;
      for (;next<len;next+=step) {
        if (i+2===p.length && len-next<6) continue;
        const a=x+dx*(next/len)+nx*offset*side, b=z+dz*(next/len)+nz*offset*side;
        // Ось +X у lampPost указывает от стойки к светильнику.
        list.push({x:a,z:b,angle:Math.atan2(-nz*side,-nx*side),s,kind});
        if (wide || width>=6) side=-side;
      }
      next-=len;
    }
  }
  return list;
}

function clear(w,post) {
  const {x,z}=post;
  // Не ставим опоры на асфальте пересекающихся дорог и вплотную к стенам.
  if (w.surf(x,z)===0) return false;
  let ok=true;
  w.around(x,z,([a,b,u,v])=>{
    const dx=u-a,dz=v-b;
    const t=clamp(((x-a)*dx+(z-b)*dz)/(dx*dx+dz*dz || 1),0,1);
    if ((a+dx*t-x)**2+(b+dz*t-z)**2<.4) ok=false;
  });
  return ok;
}

export class StreetLights {
  constructor(journey) {
    this.j=journey;
    const {app,world,root,scene}=journey, city=app.world;
    this.old={texture:U.uLamp.value,rect:U.uLampR.value.clone()};
    this.cache=new WeakMap();
    this.group=new T.Group();
    this.cap=world.low ? 240 : 520;
    const geo=new T.BufferGeometry();
    geo.setAttribute('position',new T.BufferAttribute(new Float32Array(this.cap*3),3));
    geo.setAttribute('tint',new T.BufferAttribute(new Float32Array(this.cap*3),3));
    this.halos=new T.Points(geo,city.glowMat);
    this.halos.renderOrder=5;
    this.halos.frustumCulled=false;
    this.posts=new T.InstancedMesh(lampPost(),world.kit.lamp,this.cap);
    this.posts.count=0;
    this.posts.frustumCulled=false;
    this.group.add(this.posts,this.halos);
    root.add(this.group);

    // World.lampMap работает с отдельной сценой. Буфер текущего города
    // оставляем нетронутым, чтобы сразу вернуться в него из поездки.
    const px=world.low ? 512 : 1024;
    this.patch={x:0,z:0,lights:[]};
    this.map={renderer:app.r, built:new Set([this.patch]), ls:new T.Scene(), lc:city.lc,
      lrt:new T.WebGLRenderTarget(px,px,{depthBuffer:false})};
    this.beams=new Beams(scene,app.q);
    this.near={x:0,z:0,lights:[]};
    this.view={built:new Set([this.near]),up:0,env:{},
      h:(x,z)=>world.ground(x-root.position.x,z-root.position.z)+root.position.y};
    this.elapsed=0;
  }
  place(x,z) {
    const {world:w,atlas}=this.j, R=w.low ? 420 : 590;
    this.group.position.set(x,0,z);
    this.version=w.version; this.elapsed=0; this.dirty=true;
    // У трасс без застройки оставляем темноту. Отдельные жилые улицы
    // учитываем и там, где геоданные о населённом пункте ещё неполны.
    const towns=atlas.places.filter(q=>q.kind<=3 && (q.x-x)**2+(q.z-z)**2<(R+townRadius[q.kind])**2);
    const list=[];
    for (const cell of w.cells.values()) {
      if (!this.cache.has(cell)) this.cache.set(cell,candidates(cell));
      for (const post of this.cache.get(cell)) {
        const d=(x-post.x)**2+(z-post.z)**2;
        if (d>R*R) continue;
        if (post.kind<7 && !towns.some(q=>(q.x-post.x)**2+(q.z-post.z)**2<townRadius[q.kind]**2)) {
          const slot=w.slot(post.x,post.z);
          if (!slot || ![...slot.values()].some(part=>part.walls.length)) continue;
        }
        list.push({post,d});
      }
    }
    list.sort((a,b)=>a.d-b.d);
    const occupied=new Set(), lights=this.patch.lights;
    const {position,tint}=this.halos.geometry.attributes;
    lights.length=0;
    let n=0;
    for (const {post} of list) {
      const {x:a,z:b,s,angle,kind}=post;
      const key=Math.floor(a/9)*100000+Math.floor(b/9);
      if (occupied.has(key) || !clear(w,post)) continue;
      occupied.add(key);
      const h=w.ground(a,b)+(kind>=3 ? .1 : -.075);
      matrix.makeRotationY(-angle).scale(scale.setScalar(s)).setPosition(a-x,h,b-z);
      this.posts.setMatrixAt(n,matrix);
      const hx=a-x+Math.cos(angle)*2.1*s, hz=b-z+Math.sin(angle)*2.1*s;
      position.setXYZ(n,hx,h+8.15*s,hz);
      tint.setXYZ(n,1,.74,.46);
      lights.push(hx,hz,s===1 ? 32 : 25,.95,.72,.47);
      if (++n===this.cap) break;
    }
    this.posts.count=n;
    this.posts.instanceMatrix.needsUpdate=true;
    this.halos.geometry.setDrawRange(0,n);
    position.needsUpdate=tint.needsUpdate=true;
  }
  update(dt) {
    const {p,world,root,cam,app}=this.j;
    const night=U.uNight.value, anchor=this.group.position;
    this.elapsed+=dt;
    // При полёте над дальним рельефом ячейки улиц выгружены. Достаточно
    // очистить карту света один раз до следующего снижения.
    if (this.version===undefined || (world.cells.size && Math.hypot(anchor.x-p.x,anchor.z-p.z)>56) ||
        (this.version!==world.version && (!world.cells.size || this.elapsed>.24))) this.place(p.x,p.z);
    this.group.visible=this.posts.count>0 && world.cells.size>0;
    this.halos.visible=night>.05;
    this.beams.o.visible=false;
    if (night<=.01) return;
    if (this.dirty) {
      World.prototype.lampMap.call(this.map,0,0);
      this.dirty=false;
    }
    // Сдвиг камеры меняет только начало координат текстуры. Пятна
    // остаются под головками фонарей даже при движении между ячейками.
    const ox=anchor.x+root.position.x, oz=anchor.z+root.position.z;
    U.uLamp.value=this.map.lrt.texture;
    U.uLampR.value.set(ox-SIZE/2,oz-SIZE/2,SIZE,0);
    if (night<=.12 || !this.group.visible) return;
    // У шейдера городских лучей координаты уже мировые. Передаём
    // только ближайшие светильники и переводим их в систему камеры.
    const near=this.near.lights, lights=this.patch.lights, R=this.beams.R;
    near.length=0;
    for (let i=0;i<lights.length;i+=6) {
      const x=lights[i]+ox,z=lights[i+1]+oz;
      if (Math.abs(x-cam.position.x)<R && Math.abs(z-cam.position.z)<R)
        near.push(x,z,lights[i+2],.95,.72,.47);
    }
    this.view.env.vis=this.j.atmosphere?.w.env?.vis ?? app.world.env?.vis;
    this.view.env.rain=U.uWet.value;
    this.beams.at=null;
    this.beams.draw(this.view,cam,[]);
  }
  dispose() {
    if (U.uLamp.value===this.map.lrt.texture) {
      U.uLamp.value=this.old.texture;
      U.uLampR.value.copy(this.old.rect);
    }
    this.group.removeFromParent();
    this.posts.dispose(); this.posts.geometry.dispose();
    this.halos.geometry.dispose();
    const b=this.beams.o;
    b.removeFromParent(); b.dispose(); b.geometry.dispose(); b.material.dispose();
    this.map.lpt?.geometry.dispose(); this.map.lm?.dispose(); this.map.lrt.dispose();
  }
}
