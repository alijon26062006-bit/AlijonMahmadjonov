// Stream the national map into the same Three.js renderer used by the city.
// All meshes own local vertex buffers. Shared assets (the urban tree kit) stay in World.
import * as T from 'three';
import { updateTerrain, disposeTerrain } from './taj-terrain.js';
import { Aerial } from './taj-aerial.js';
import { houses } from './arch.js';
import { patch, std } from './world.js';
import { CELL, clamp, dist, project } from './taj-data.js';
import { grove, LANDMARKS, landmarkModel } from './landmarks.js';

export const landmarks = LANDMARKS.map(l => ({ ...l, ...project(l.lon,l.lat), kind:8 }));
const color = hex => new T.Color(hex).toArray();
const asphalt=color(0x505459), dirt=color(0xb29a77), stripe=color(0xe9e5cf), kerb=color(0xbab6a9);
const river=color(0x478b99), green=color(0x778b4a), white=color(0xffffff), shadow=color(0x464033);
const walls=[0xe7c797,0xbfb9aa,0xdbd5c4,0xd3ac8e,0xe4d7b8,0xceb396].map(color);
const roofs=[0x824b39,0x77818b,0x8a8375,0x566b70,0x985a49,0xa99f92].map(color);
const hash=(x,y)=>{const k=Math.sin(x*12.9898+y*78.233)*43758.545;return k-Math.floor(k)};
const PI=Math.PI;

// Layer numbers come from the original city ground shader. A private material
// keeps its plaza, snow line and runway flags independent of the current district.
const layer=new Map([[asphalt,0],[stripe,7],[white,7],[kerb,1],[river,5],[green,2],[dirt,9]]);
function paving(kit,offset) {
  const mat=kit.ground.clone();
  mat.customProgramCacheKey=()=> 'taj-city-ground';
  mat.onBeforeCompile=shader=>{
    kit.ground.onBeforeCompile(shader);
    Object.assign(shader.uniforms,{
      uTajAnchor:{value:offset},uPaint:{value:1},
      uPlaza:{value:new T.Vector3()},uPeak:{value:4100}
    });
    // Texture coordinates are fixed on the road. Leave vW alone for local
    // lighting, viewing direction and depth (the floating origin follows the car).
    const src=shader.fragmentShader;
    const a=src.indexOf('#include <color_fragment>'),b=src.indexOf('#include <lights_fragment_end>',a);
    if(a<0 || b<0)throw Error('Изменилась структура материала дорог');
    shader.fragmentShader='uniform vec2 uTajAnchor;\n'+src.slice(0,a)+
      src.slice(a,b).replaceAll('vW.xz','(vW.xz + uTajAnchor)')+src.slice(b);
  };
  mat.userData.paving=true;
  mat.polygonOffset=true;mat.polygonOffsetFactor=-1;mat.polygonOffsetUnits=-3;
  return mat;
}

class Batch {
  constructor(x,z) { this.x=x;this.z=z;this.p=[];this.ix=[];this.c=[];this.uv=[];this.layers=[];this.meta=[]; }
  v(x,y,z,col,u=0,v=0) {
    const id=this.p.length/3;
    this.p.push(x-this.x,y,z-this.z);
    this.layers.push(layer.get(col)??19);this.c.push(...col);this.uv.push(u,v);return id;
  }
  quad(a,b,c,d,col) {
    const n=this.v(...a,col);this.v(...b,col);this.v(...c,col);this.v(...d,col);
    this.ix.push(n,n+1,n+2,n,n+2,n+3);
  }
  finish(parent,mat) {
    // Synchronous callers use the same geometry builder.
    const steps=this.build(parent,mat);
    let result;
    do { result=steps.next(); } while(!result.done);
    return result.value;
  }
  *build(parent,mat) {
    if (!this.p.length) return;
    const g=new T.BufferGeometry();
    g.setAttribute('position',new T.Float32BufferAttribute(this.p,3));
    this.p=null;
    yield;
    g.setAttribute('uv',new T.Float32BufferAttribute(this.uv,2));
    this.uv=null;
    if(this.meta.length) {
      g.setAttribute('meta',new T.Int16BufferAttribute(this.meta,4));
      g.setAttribute('fuv',g.attributes.uv);
    }
    if(mat.userData.paving)g.setAttribute('layer',new T.Uint8BufferAttribute(this.layers,1));
    this.meta=this.layers=null;
    yield;
    g.setAttribute('color',new T.Float32BufferAttribute(this.c,3));
    this.c=null;
    g.setIndex(this.ix);this.ix=null;
    yield;
    yield* shadeBatch(g);
    const m=new T.Mesh(g,mat);m.position.set(this.x,0,this.z);parent.add(m);
    m.receiveShadow=true;m.castShadow=!!mat.userData.building;
    return m;
  }
}

// Static indexed batches only. Same area-weighted normals and sphere as
// BufferGeometry, with checkpoints even on a single very dense street mesh.
function* shadeBatch(g) {
  const p=g.attributes.position.array, ix=g.index.array;
  const n=new Float32Array(p.length);
  for(let i=0;i<ix.length;i+=3) {
    const a=ix[i]*3,b=ix[i+1]*3,c=ix[i+2]*3;
    const ux=p[c]-p[b],uy=p[c+1]-p[b+1],uz=p[c+2]-p[b+2];
    const vx=p[a]-p[b],vy=p[a+1]-p[b+1],vz=p[a+2]-p[b+2];
    const x=uy*vz-uz*vy,y=uz*vx-ux*vz,z=ux*vy-uy*vx;
    n[a]+=x;n[a+1]+=y;n[a+2]+=z;
    n[b]+=x;n[b+1]+=y;n[b+2]+=z;
    n[c]+=x;n[c+1]+=y;n[c+2]+=z;
    if(i%3072===0)yield;
  }
  const box=new T.Box3(),v=new T.Vector3();
  for(let i=0;i<n.length;i+=3) {
    v.fromArray(n,i).normalize().toArray(n,i);
    box.expandByPoint(v.fromArray(p,i));
    if(i%3072===0)yield;
  }
  g.setAttribute('normal',new T.BufferAttribute(n,3));
  const center=box.getCenter(new T.Vector3());
  let r2=0;
  for(let i=0;i<p.length;i+=3) {
    r2=Math.max(r2,center.distanceToSquared(v.fromArray(p,i)));
    if(i%6144===0)yield;
  }
  g.boundingSphere=new T.Sphere(center,Math.sqrt(r2));
}

function dispose(group,owned=false) {
  group.removeFromParent();
  group.traverse(o=>{
    if (o.isInstancedMesh) o.dispose();
    if (o.userData.keep) return;
    o.geometry?.dispose();
    if (owned && o.material) {
      for (const m of [].concat(o.material)) {
        for (const q of Object.values(m)) if (q?.isTexture) q.dispose();
        m.dispose();
      }
    }
  });
}

function polygon(batch,p,h,c) {
  if (p.length<6) return;
  const contour=[];
  const base=batch.p.length/3;
  for(let i=0;i<p.length;i+=2) {
    const x=p[i],z=p[i+1];
    contour.push(new T.Vector2(x,z));batch.v(x,typeof h==='number'?h:h(x,z),z,c);
  }
  for (const [i,j,k] of T.ShapeUtils.triangulateShape(contour,[])) batch.ix.push(base+i,base+k,base+j);
}

// Feed the original Dushanbe house generator its compact contour format.
// Keep a bounded detail budget for dense neighbourhoods on phones.
function* district(w,cell,x,z) {
  if(!cell.bm.length)return;
  const group=new T.Group();
  group.position.set(x,0,z);
  const view={kit:w.kit,h:(a,b)=>w.atlas.ground(a,b),surf:(a,b)=>w.surf(a,b,cell.pending),
    up:.075,map:{V:(Type,data)=>data}};
  const input={bm:cell.bm,bp:cell.bp,bs:Uint8Array.from(cell.bs)};
  cell.base.add(group);
  try { yield* houses(view,input,x,z,group); }
  finally { view.neonGeo?.dispose(); }
}
function addBuilding(w,cell,flat,wall,p,meta,kind) {
  const x=p[0],z=p[1], seed=hash(x,z), h=meta*.1;
  if (w.closeMarks.some(site=>Math.hypot(x-site.x,z-site.z)<site.radius*.86)) return;
  let cx=0,cz=0;
  for (let i=0;i<p.length;i+=2) {cx+=p[i];cz+=p[i+1];}
  cx/=p.length/2;cz/=p.length/2;
  if (w.closeMarks.some(site=>Math.hypot(cx-site.x,cz-site.z)<site.radius*.8)) return;
  const base=w.atlas.ground(cx,cz), y=base+h;
  const material=Math.floor(seed*65535);
  const type=h<3.2?17:kind===33?(h>=10?19:13):h<=6?15+material%2:h<=11?material%3:h<=23?2+material%2:4+material%4;
  const detail=p.length>=6 && p.length<=140 && cell.budget>=p.length/2 && h>=2 &&
    p.every((v,i)=>Math.abs(v-(i%2?wall.z:wall.x))<1010);
  if(detail) {
    cell.budget-=p.length/2;
    cell.bm.push(p.length/2,meta,type,material);
    for(let i=0;i<p.length;i+=2) {
      const a=p[i],b=p[i+1],u=p[(i+2)%p.length],v=p[(i+3)%p.length];
      cell.bp.push(Math.round((a-wall.x)*32),Math.round((b-wall.z)*32));
      cell.bs.push(kind===33 && h>=5 && Math.hypot(a-u,b-v)>6 ? 1:0);
      w.line(cell,[a,b,u,v,y],true);
    }
    return;
  }
  const c=walls[Math.floor(seed*walls.length)].map(v=>v*.4+.53);
  const roof=roofs[Math.floor(hash(z,x)*roofs.length)];
  const levels=Math.max(1,Math.round(h/3.2));
  const windows=h>3.1 && kind!==33;
  for(let i=0;i<p.length;i+=2) {
    const a=p[i],b=p[i+1],u=p[(i+2)%p.length],v=p[(i+3)%p.length];
    const len=Math.hypot(u-a,v-b);
    if (len<.1) continue;
    const foot=Math.min(base-.65,w.atlas.ground(a,b)-.22,w.atlas.ground(u,v)-.22);
    const q=windows && len>2.5?wall:flat;
    const nx=Math.max(1,Math.floor(len/3.45));
    const k=q.v(a,base,b,c,0,0);
    q.v(u,base,v,c,nx/4,0);q.v(u,y,v,c,nx/4,levels/4);q.v(a,y,b,c,0,levels/4);
    if(q===wall)for(let j=0;j<4;j++)q.meta.push([13,1,2,12,3,14,15,16][type]??0,material%251,0,j<2?0:h*50);
    q.ix.push(k,k+1,k+2,k,k+2,k+3);
    flat.quad([a,foot,b],[u,foot,v],[u,base+.06,v],[a,base+.06,b],shadow);
    flat.quad([a,y-.16,b],[u,y-.16,v],[u,y+.09,v],[a,y+.09,b],roof);
    w.line(cell,[a,b,u,v,y],true);
  }
  polygon(flat,p,y+.08,roof);
}

function* road(w,cell,batch,kind,meta,p,trees) {
  const width=(meta&1023)*.1, flags=meta>>10, wet=kind>=24;
  const stoneRoad=kind<12 && !(flags&16);
  const col=wet?river:stoneRoad?asphalt:kind===12 || kind===14?kerb:dirt;
  const lanes=clamp(Math.round(width/3.5),2,5);
  const stripeOn=stoneRoad && width>=5.8 && kind<=7 && (!(flags&1) || width>=6.3);
  const edgeOn=stoneRoad && width>=6 && kind<=5;
  const avenue=cell.urban && kind<=5 && width>=6;
  const walk=kind<=7 && (avenue || kind>=3) && !(flags&22);
  const both=!(flags&1) || !avenue;
  const sidewalk=avenue?3.35:1.7;
  let treeAt=5+hash(p[0],p[1])*6;
  const half=width*.5, surface=wet?-.04:stoneRoad?.075:.045;
  let last,chain=0;
  let hasRoad=false;
  for (let i=2;i<p.length;i+=2) {
    if(i%16===0)yield;
    const a=p[i-2],b=p[i-1],u=p[i],v=p[i+1];
    const dx=u-a,dz=v-b,L=Math.hypot(dx,dz);
    if (!L) continue;
    const seg=[a,b,u,v,half,kind,flags];
    if (!wet) {
      w.line(cell,seg,false);
      hasRoad=true;
    }
    const nx=-dz/L,nz=dx/L,steps=Math.ceil(L/(wet?16:7));
    const cross=(t,offset,up)=>{
      const x=a+dx*t+nx*offset,z=b+dz*t+nz*offset;
      return [x,w.atlas.ground(x,z)+surface+up,z];
    };
    function row(t,normalX,normalZ) {
      const x=a+dx*t,z=b+dz*t;
      const at=(k,up=0)=>{
        const xx=x+normalX*k,zz=z+normalZ*k;
        return [xx,w.atlas.ground(xx,zz)+surface+up,zz];
      };
      const q=[at(-half),at(half)];
      if (walk) q.push(at(-half-sidewalk,.126),at(half+sidewalk,.126),at(-half,.12),at(half,.12));
      if (edgeOn) q.push(at(-half+.21,.025),at(-half+.36,.025),at(half-.21,.025),at(half-.36,.025));
      return q;
    }
    if (!last) last=row(0,nx,nz);
    for(let j=1;j<=steps;j++) {
      if(j%32===0)yield;
      let mx=nx,mz=nz;
      if (j===steps && i+2<p.length) {
        const du=p[i+2]-u,dv=p[i+3]-v,D=Math.hypot(du,dv)||1;
        const s=Math.max(.8,1+(-dv*nx+du*nz)/D);
        mx=(nx-dv/D)/s;mz=(nz+du/D)/s;
      }
      const r=row(j/steps,mx,mz);
      const join=(k,l,c)=>batch.quad(last[k],last[l],r[l],r[k],c);
      join(0,1,col);
      if(walk) {
        if(both) {join(2,4,kerb);join(4,0,kerb)}
        join(1,5,kerb);join(5,3,kerb);
      }
      if(edgeOn) {const k=walk?6:2;join(k,k+1,stripe);join(k+2,k+3,stripe);}
      last=r;
    }
    if (stripeOn) for(let d=(9-chain%9)%9;d<L;d+=9) {
      const t=d/L, t1=Math.min(1,(d+3.8)/L);
      for(let k=1;k<lanes;k++) {
        const at=width*k/lanes-half;
        batch.quad(cross(t,at-.081,.04),cross(t,at+.081,.04),cross(t1,at+.081,.04),cross(t1,at-.081,.04),stripe);
      }
    }
    if (avenue && walk) {
      for(;treeAt<L;treeAt+=12.5) {
        for(const sign of both?[1,-1]:[1]) {
          const [x,y,z]=cross(treeAt/L,sign*(half+sidewalk-.55),.08);
          if(y<2750)cell.rows.push([x,y,z,kind<=3?0:2,.73+hash(x,z)*.24]);
        }
      }
      treeAt-=L;
    } else if (walk && hash(a,b)>.25) for (let d=6;d<L;d+=17) {
      const [x,y,z]=cross(d/L,(hash(a+d,b)<.5?-1:1)*(half+2.5),0);
      if (y<2650 && trees.length<60) trees.push([x,y,z,kind%2?1:0,.58+hash(z,x)*.29]);
    }
    chain+=L;
  }
  if (hasRoad) cell.paths.push({kind,flags,width,p});
}

function within(x,z,p) {
  let inside=false;
  for (let i=0,j=p.length-2;i<p.length;j=i,i+=2) {
    if ((p[i+1]>z)!==(p[j+1]>z) && x<(p[j]-p[i])*(z-p[i+1])/(p[j+1]-p[i+1])+p[i]) inside=!inside;
  }
  return inside;
}

// Build off-scene. Only one unfinished cell owns scratch arrays at a time.
function* makeCell(w,cell,i,j) {
  const x=i*CELL,z=j*CELL, terrain=w.atlas, base=cell.base;
  const flat=new Batch(x,z),wall=new Batch(x,z),streets=new Batch(x,z),trees=[];
  cell.urban=terrain.places.some(t=>t.kind<=3 && dist(t,cell)<[4850,2250,960,600][t.kind]);
  cell.rows=[];
  cell.bm=[];cell.bp=[];cell.bs=[];cell.budget=w.low?245:570;
  const buildings=[],features=[];
  w.atlas.cell(i,j,(k,m,p)=>{
    if(k>=32)buildings.push({p,m,k,d:Math.hypot(p[0]-w.center.x,p[1]-w.center.z)});
    else features.push({k,m,p});
  });
  for(let i=0;i<features.length;i++) {
    yield;
    const {k,m,p}=features[i];
    features[i]=null;
    if(k<=25) yield* road(w,cell,streets,k,m,p,trees);
    else {
      const lake=k===26;
      polygon(streets,p,(a,b)=>terrain.ground(a,b)+(lake?.11:.02),lake?river:green);
      if (!lake) {
        const xs=p.filter((_,n)=>!(n%2)), zs=p.filter((_,n)=>n%2);
        const l=Math.min(...xs),r=Math.max(...xs),t=Math.min(...zs),b=Math.max(...zs);
        const count=Math.min((r-l)*(b-t)/90,85);
        for (let n=0;n<count && trees.length<80;n++) {
          const a=l+hash(n,l)*(r-l),c=t+hash(t,n)*(b-t);
          if (within(a,c,p)) trees.push([a,terrain.ground(a,c),c,n%3?3:4,.6+hash(a,c)*.35]);
        }
      }
    }
  }
  yield;
  buildings.sort((a,b)=>a.d-b.d);
  for(let i=0;i<buildings.length;i++) {
    if(i%4===0)yield;
    const h=buildings[i];
    addBuilding(w,cell,flat,wall,h.p,h.m,h.k);
    buildings[i]=null;
  }
  yield;
  yield* district(w,cell,x,z);
  delete cell.bp;delete cell.bm;delete cell.bs;
  yield;
  yield* flat.build(base,w.mat.flat);
  yield* wall.build(base,w.mat.windows);
  yield* streets.build(base,w.mat.road);
  yield;
  // Keep junctions, façades and the carriageway clear of planted trees.
  const planted=new Set();
  cell.rows.sort((a,b)=>Math.hypot(a[0]-w.center.x,a[2]-w.center.z)-Math.hypot(b[0]-w.center.x,b[2]-w.center.z));
  for(const tree of cell.rows) {
    if(planted.size>=(w.low?94:156))break;
    const [a,,b]=tree,key=Math.floor(a/6)*100000+Math.floor(b/6);
    yield;
    if(planted.has(key) || w.surf(a,b,cell.pending)===0)continue;
    let near=false;
    w.around(a,b,([x,z,u,v])=>{
      const dx=u-x,dz=v-z,f=clamp(((a-x)*dx+(b-z)*dz)/(dx*dx+dz*dz||1),0,1);
      if((x+dx*f-a)**2+(z+dz*f-b)**2<2.25)near=true;
    },cell.pending);
    if(!near) {trees.push(tree);planted.add(key)}
  }
  delete cell.rows;
  if(trees.length) {
    yield;
    cell.trees=grove(w.kit,trees.map(([a,h,c,k,s])=>[a-x,h,c-z,k,s]));
    cell.trees.position.set(x,0,z);base.add(cell.trees);
    cell.trees.visible=dist(cell,w.center)<490;
    if(cell.trees.visible)cell.trees.userData.update(w.center.x,w.center.z,w.low);
  }
}

function runway(r,mat) {
  const group=new T.Group(), batch=new Batch(0,0);
  group.position.set(r.x,r.h,r.z);group.rotation.y=-r.yaw;
  const rect=(x,d,w,l,c,y)=>batch.quad([x-w/2,y,-d],[x+w/2,y,-d],[x+w/2,y,-d-l],[x-w/2,y,-d-l],c);
  rect(0,0,46,r.length,asphalt,.17);
  for (const sign of [-1,1]) {
    rect(sign*21,0,.45,r.length,stripe,.21);
    for(let k=0;k<5;k++) for(const d of [12,r.length-42])rect(sign*(2.4+k*3.7),d,1.85,30,stripe,.225);
    for(let k=20;k<r.length-30;k+=52)rect(sign*23,k,.55,.55,white,.3);
  }
  for(let k=66;k<r.length-65;k+=45)rect(0,k,.9,24,white,.215);
  batch.finish(group,mat);return group;
}

// A hidden tab may pause animation frames indefinitely. Let the player leave
// the loading screen even then, without retaining an unfinished district.
function nextFrame(signal) {
  return new Promise(resolve=>{
    const finish=()=>{signal?.removeEventListener('abort',abort);resolve();};
    const id=globalThis.requestAnimationFrame?requestAnimationFrame(finish):setTimeout(finish,0);
    function abort() {
      if(globalThis.requestAnimationFrame)cancelAnimationFrame(id);
      else clearTimeout(id);
      finish();
    }
    signal?.addEventListener('abort',abort,{once:true});
  });
}

const seam=40;
export class Landscape {
  constructor(atlas,root,kit,low) {
    this.root=root;this.atlas=atlas;this.kit=kit;this.low=low;
    this.cells=new Map();this.hills=[];this.slots=new Map();this.marks=new Map();this.strips=new Map();
    this.map={};this.weather='clear';this.version=0;
    const opt={vertexColors:true,side:T.DoubleSide};
    this.offset=new T.Vector2();
    this.mat={
      flat:patch(std(opt),{key:'taj-wall',hab:'3.'}),
      windows:kit.facade.clone(),
      road:paving(kit,this.offset),hill:patch(std({vertexColors:true}),{key:'taj-hill'})
    };
    this.aerial=new Aerial(this);
    this.mat.windows.onBeforeCompile=kit.facade.onBeforeCompile;
    this.mat.windows.customProgramCacheKey=kit.facade.customProgramCacheKey;
    this.mat.windows.side=T.DoubleSide;
    this.mat.flat.userData.building=this.mat.windows.userData.building=true;
  }
  ground(x,z) { return this.atlas.ground(x,z)+.075; }
  normal(x,z,n) { return n.set(this.ground(x-1,z)-this.ground(x+1,z),2,this.ground(x,z-1)-this.ground(x,z+1)).normalize(); }
  line(cell,g,wall) {
    const [x,z,u,v]=g, margin=wall?6:g[4]+3, slots=cell.pending || this.slots;
    for(let i=Math.floor((Math.min(x,u)-margin)/40);i<=Math.floor((Math.max(x,u)+margin)/40);i++) {
      for(let j=Math.floor((Math.min(z,v)-margin)/40);j<=Math.floor((Math.max(z,v)+margin)/40);j++) {
        const key=i*20000+j;
        let bucket=slots.get(key);
        if(!bucket) {bucket=new Map();slots.set(key,bucket);}
        if(!bucket.has(cell)) bucket.set(cell,{roads:[],walls:[]});
        bucket.get(cell)[wall?'walls':'roads'].push(g);cell.slots.add(key);
      }
    }
  }
  slot(x,z,pending) {
    const key=Math.floor(x/40)*20000+Math.floor(z/40), live=this.slots.get(key);
    // Tree placement sees the new streets too, while traffic sees live cells only.
    const own=pending?.get(key);
    return own && live ? new Map([...live,...own]) : own || live;
  }
  around(x,z,visit,pending) {
    const s=this.slot(x,z,pending);
    if(s) for(const part of s.values()) for(const g of part.walls) visit(g);
  }
  surf(x,z,pending) {
    const slot=this.slot(x,z,pending);
    if(slot) for(const bucket of slot.values())for (const [a,b,u,v,w,k,flag] of bucket.roads) {
      const dx=u-a,dz=v-b,f=clamp(((x-a)*dx+(z-b)*dz)/(dx*dx+dz*dz||1),0,1);
      if((a+dx*f-x)**2+(b+dz*f-z)**2<w*w) return k<=11 && !(flag&16)?0:1;
    }
    return 2;
  }
  ready(x,z) {
    // Include a margin at cell boundaries for walls extending across a seam.
    for(let i=Math.floor((x-seam)/CELL);i<=Math.floor((x+seam)/CELL);i++)
      for(let j=Math.floor((z-seam)/CELL);j<=Math.floor((z+seam)/CELL);j++)
        if(!this.cells.has(i*2000+j))return false;
    return true;
  }
  cancelCell() {
    if(!this.job)return;
    this.job.steps.return();
    dispose(this.job.cell.base);
    this.job=null;
  }
  async warmup(p,signal) {
    // A shifted spawn (e.g. parked aircraft) may straddle two source tiles.
    if(!this.disposed && !signal?.aborted && [-seam,seam].some(dx=>
      [-seam,seam].some(dz=>!this.atlas.ready(p.x+dx,p.z+dz,false)))) {
      await this.atlas.around(p.x,p.z);
    }
    while(!this.disposed && !signal?.aborted) {
      if(this.update(p,0,false,true))return true;
      await nextFrame(signal);
    }
    this.cancelCell();
    return false;
  }
  update(p,altitude,all=false,warming=false) {
    const {x,z}=p, aerial=altitude>750;
    this.center=p;this.offset.set(x%8192,z%8192);
    updateTerrain(this,p,aerial,all);
    this.closeMarks=landmarks.filter(s=>dist(s,p)<1800);
    for(const [id,m] of this.marks) if(dist(m,p)>1350 || aerial) {
      if(m.group)dispose(m.group,true);this.marks.delete(id);
    }
    for(const site of this.closeMarks) if (!aerial && dist(site,p)<980 && !this.marks.has(site.id)) {
      const point={...site};this.marks.set(site.id,point);
      landmarkModel(site.id).then(g=>{
        if(this.marks.get(site.id)!==point) { dispose(g,true);return; }
        g.position.set(site.x,this.ground(site.x,site.z),site.z);this.root.add(g);point.group=g;
      }).catch(e=>console.warn(site.name,e));
    }
    for(const field of this.atlas.fields) {
      const d=dist(p,field);
      if(d<10000 && !this.strips.has(field)) {
        const strip=runway(field,this.mat.road);this.strips.set(field,strip);this.root.add(strip);
      } else if(d>12000 && this.strips.has(field)) {
        dispose(this.strips.get(field));this.strips.delete(field);
      }
    }
    const range=this.low?820:1050;
    for (const [key,c] of this.cells) {
      const d=dist(p,c);
      if(d>range+170 || aerial) {
        for(const id of c.slots) {
          const bucket=this.slots.get(id);bucket.delete(c);if(!bucket.size)this.slots.delete(id);
        }
        dispose(c.base);this.cells.delete(key);this.version++;
      } else if(c.trees) { c.trees.visible=d<490; if(c.trees.visible)c.trees.userData.update?.(x,z,this.low); }
    }
    this.aerial.update(p,altitude);
    if(aerial) {this.cancelCell();return;}
    const next=[], a=Math.floor(x/CELL), b=Math.floor(z/CELL);
    for(let i=a-2;i<=a+2;i++)for(let j=b-2;j<=b+2;j++) {
      const key=i*2000+j, u=(i+.5)*CELL,v=(j+.5)*CELL, d=Math.hypot(u-x,v-z);
      if(d>range || this.cells.has(key) || !this.atlas.ready(u,v,false))continue;
      next.push({i,j,d,key});
    }
    next.sort((a,b)=>a.d-b.d);
    // Keep working on a nearby cell across small movements, but preempt it
    // after a jump to a new area or if the driver's own cell isn't ready.
    if(this.job) {
      const at=next.findIndex(q=>q.key===this.job.key);
      if(at<0 || (at>0 && !this.ready(x,z)))this.cancelCell();
      else if(at>0)next.unshift(...next.splice(at,1));
    }
    const deadline=performance.now()+(warming?8:this.low?2:3);
    let built=0;
    for(const {i,j,key} of next) {
      if(warming && this.cells.size>=9 && this.ready(x,z))break;
      if(!this.job) {
        const cell={base:new T.Group(),paths:[],slots:new Set(),pending:new Map(),x:(i+.5)*CELL,z:(j+.5)*CELL};
        this.job={cell,key,steps:makeCell(this,cell,i,j)};
      }
      const {steps,cell}=this.job;
      while(!steps.next().done)if(!all && performance.now()>=deadline)return false;
      // One publication point for geometry, road lanes and collision data.
      for(const [id,part] of cell.pending) {
        const bucket=this.slots.get(id);
        if(bucket)bucket.set(cell,part.get(cell));
        else this.slots.set(id,part);
      }
      delete cell.pending;
      this.cells.set(key,cell);this.root.add(cell.base);this.version++;
      this.job=null;
      if(++built===9 || (!all && (!warming || performance.now()>=deadline)))break;
    }
    return warming && this.hills.filter(Boolean).length>=4 && this.ready(x,z) &&
      (this.cells.size>=9 || built===next.length);
  }
  dispose() {
    this.disposed=true;
    this.cancelCell();
    for(const c of this.cells.values()) dispose(c.base);
    this.cells.clear();this.slots.clear();
    disposeTerrain(this);
    for(const m of this.marks.values()) if(m.group)dispose(m.group,true);
    this.marks.clear();this.aerial.dispose();
    for(const s of this.strips.values())dispose(s);
    this.strips.clear();
    for(const m of Object.values(this.mat))m.dispose();
  }
}
