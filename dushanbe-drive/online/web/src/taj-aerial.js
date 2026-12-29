// Оба слоя нанесены прямо на рельеф. Фильтрация mipmap сглаживает линии вдали.
// В воздухе остаются освещение и туман основного материала, без второй поверхности.
import * as T from 'three';
import { CELL, TILE, clamp } from './taj-data.js';

const shader = /* glsl */`
if (uFlight.x > .001) {
  vec2 wp = vW.xz + uFlight.zw;
  vec2 a = (wp - uMapFar.xy) * uMapFar.z + .5;
  vec2 b = (wp - uMapNear.xy) * uMapNear.z + .5;
  vec4 broad = texture2D(uSurvey, a);
  vec4 local = texture2D(uRoofs, b);
  float outer = 1. - smoothstep(.36,.498,max(abs(a.x-.5),abs(a.y-.5)));
  float inner = 1. - smoothstep(.31,.495,max(abs(b.x-.5),abs(b.y-.5)));
  float visible = uFlight.x * mix(smoothstep(640.,1250.,length(vW.xz)),1.,uFlight.y);
  vec3 ground = mix(diffuseColor.rgb,broad.rgb,broad.a*outer*.93);
  ground = mix(ground,local.rgb,local.a*inner);
  diffuseColor.rgb = mix(diffuseColor.rgb,ground,visible);
}`;

class Sheet {
  constructor(size,span) {
    this.size=size; this.span=span;
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=size;
    this.g=canvas.getContext('2d',{willReadFrequently:true});
    this.map=new T.CanvasTexture(canvas);
    this.map.flipY=false;
    this.map.colorSpace=T.SRGBColorSpace;
    this.map.anisotropy=4;
    this.origin=new T.Vector3(0,0,1/span);
    this.upload=0;
  }
  move(p,step,retain) {
    const o=this.origin, g=this.g, k=this.size/this.span;
    if (this.ready && Math.max(Math.abs(p.x-o.x),Math.abs(p.z-o.y))<step*1.25) return false;
    const x=Math.round(p.x/step)*step, z=Math.round(p.z/step)*step;
    g.resetTransform();
    if (this.ready && retain && Math.abs(x-o.x)<this.span && Math.abs(z-o.y)<this.span) {
      // Spans and shifts are exact multiples of the texel size.
      g.globalCompositeOperation='copy';
      g.drawImage(g.canvas,(o.x-x)*k,(o.y-z)*k);
      g.globalCompositeOperation='source-over';
    } else if(this.ready) g.clearRect(0,0,this.size,this.size);
    o.set(x,z,1/this.span);
    g.setTransform(k,0,0,k,(this.span*.5-x)*k,(this.span*.5-z)*k);
    g.lineCap='round';g.lineJoin='round';
    this.ready=true;
    this.dirty=true;
    this.upload=0;
    return true;
  }
  flush(now) {
    if (this.dirty && now>=this.upload) {
      this.map.needsUpdate=true;
      this.dirty=false;
      this.upload=now+320;
    }
  }
}

function line(path,p,start=0,scale=1) {
  path.moveTo(p[start]*scale,p[start+1]*scale);
  for(let k=start+2;k<p.length;k+=2) path.lineTo(p[k]*scale,p[k+1]*scale);
}
function paint(g,path,color,width) {
  if (!path) return;
  if (width) { g.lineWidth=width;g.strokeStyle=color;g.stroke(path); }
  else { g.fillStyle=color;g.fill(path); }
}

// The overview is stored in decametres. Group strokes to keep the Canvas API
// cost independent of the number of OSM ways in a city centre.
function* overview(sheet,info) {
  const {x,y:z}=sheet.origin, r=sheet.span*.51, g=sheet.g;
  const paths=[];
  function* collect(lines,category,start) {
    let count=0;
    for (const p of lines) {
      if (++count%640===0) yield;
      let l=Infinity,t=Infinity,h=-Infinity,b=-Infinity;
      for(let k=start;k<p.length;k+=2) {
        l=Math.min(l,p[k]);h=Math.max(h,p[k]);
        t=Math.min(t,p[k+1]);b=Math.max(b,p[k+1]);
      }
      if(l*10>x+r || h*10<x-r || t*10>z+r || b*10<z-r)continue;
      const i=category || (p[0]<=3?1:2);
      line(paths[i] ||= new Path2D(),p,start,10);
      if(i===4)paths[i].closePath();
    }
  }
  yield* collect(info.overview,0,1);
  yield* collect(info.rivers,3,0);
  yield* collect(info.lakes,4,0);
  paint(g,paths[4],'#3e798d');
  yield;
  paint(g,paths[3],'#376e88',53);
  yield;
  paint(g,paths[2],'#7f7765',25);
  yield;
  paint(g,paths[1],'#6c675d',51);
  paint(g,paths[1],'#baa88b',20);
}

const cover=['#5e763f','#477b80','#427888','#958057','#635e57','#504e49',
  '#a7765d','#838991','#b5a592','#795a52','#667078','#aea797'];
function drawCell(sheet,atlas,i,j) {
  const g=sheet.g, paths=[];
  atlas.cell(i,j,(kind,meta,p)=>{
    let n;
    if(kind>=32) n=6+(Math.floor(p[0]*3+p[1]*7)%6);
    else if(kind===27)n=0;
    else if(kind===26)n=1;
    else if(kind>=24)n=2;
    else if(kind>11 || ((meta>>10)&4))return;
    else n=kind<=5?5:kind<=8?4:3;
    const path=paths[n] ||= new Path2D();
    line(path,p);
    if(n<=1 || n>=6)path.closePath();
  });
  if (!paths.length)return;
  // A narrow verge, then the road centre. Roof shapes use the mapped outlines.
  paint(g,paths[0],cover[0]);
  paint(g,paths[1],cover[1]);
  paint(g,paths[2],cover[2],17);
  paint(g,paths[3],cover[3],6);
  paint(g,paths[4],'#8e8a6e',22);
  paint(g,paths[4],cover[4],9);
  paint(g,paths[5],'#b5ae93',27);
  paint(g,paths[5],cover[5],15);
  g.translate(-4,5);
  for(let n=6;n<paths.length;n++)paint(g,paths[n],'#433e36');
  g.translate(4,-5);
  for(let n=6;n<paths.length;n++)paint(g,paths[n],cover[n]);
  sheet.dirty=true;
}

export class Aerial {
  constructor(world) {
    this.world=world;
    this.drawn=new Set();
    this.queue=[];
    this.fetchAt=0;
  }
  start() {
    const w=this.world,mat=w.mat.hill;
    const far=this.far=new Sheet(768,48000);
    far.display=far.origin.clone();
    const near=this.near=new Sheet(w.low?1024:1536,12000);
    const flight=this.flight=new T.Vector4();
    const {onBeforeRender,onBeforeCompile,customProgramCacheKey}=mat;
    this.restore=()=>{
      Object.assign(mat,{onBeforeRender,onBeforeCompile,customProgramCacheKey});
      mat.needsUpdate=true;
    };
    mat.customProgramCacheKey=()=>customProgramCacheKey.call(mat)+'-flight';
    mat.onBeforeRender=function(...args) {
      onBeforeRender.call(this,...args);
      // The floating origin is updated after simulation, just before rendering.
      flight.z=-w.root.position.x;flight.w=-w.root.position.z;
    };
    mat.onBeforeCompile=function(s,r) {
      onBeforeCompile.call(this,s,r);
      Object.assign(s.uniforms,{
        uSurvey:{value:far.map}, uRoofs:{value:near.map}, uFlight:{value:flight},
        uMapFar:{value:far.display}, uMapNear:{value:near.origin}
      });
      const at='#include <color_fragment>';
      s.fragmentShader='uniform sampler2D uSurvey,uRoofs; uniform vec4 uFlight; uniform vec3 uMapFar,uMapNear;\n'+
        s.fragmentShader.replace(at,at+'\n'+shader);
    };
    mat.needsUpdate=true;
  }
  update(p,altitude) {
    if (altitude<15) {
      if (this.flight)this.flight.x=0;
      return;
    }
    if (!this.flight)this.start();
    const {near,far,world}=this, atlas=world.atlas, now=performance.now();
    this.flight.x=clamp((altitude-30)/120,0,1);
    this.flight.y=clamp((altitude-600)/150,0,1);
    if (far.move(p,8000,false))this.overview=overview(far,atlas.info);
    if (this.overview) {
      const end=performance.now()+.6;
      for(let n=0;n<3 && performance.now()<end;n++) {
        if (this.overview.next().done) {
          this.overview=null;
          // Keep the old survey positioned correctly while assembling its replacement.
          far.display.copy(far.origin);
          far.flush(now);
          break;
        }
      }
    }
    const moved=near.move(p,1500,true);
    if (moved || this.revision!==atlas.revision) {
      this.revision=atlas.revision;
      const x=near.origin.x/CELL,z=near.origin.y/CELL;
      const keep=new Set();
      this.queue.length=0;
      for(let i=x-12;i<x+12;i++)for(let j=z-12;j<z+12;j++) {
        const id=i*2000+j;
        if(this.drawn.has(id)) {keep.add(id);continue;}
        const key='v'+Math.floor(i*CELL/TILE)+'-'+Math.floor(j*CELL/TILE);
        if (atlas.tiles.has(key))this.queue.push({i,j,id,d:(i+.5-x)**2+(j+.5-z)**2});
      }
      this.drawn=keep;
      this.queue.sort((a,b)=>b.d-a.d);
    }
    // Load only missing adjacent vector tiles. Atlas already manages heights.
    if (now>=this.fetchAt && !this.waiting) {
      this.fetchAt=now+2000;
      const pending=[];
      for(let i=Math.floor((p.x-6000)/TILE);i<=Math.floor((p.x+6000)/TILE);i++)
        for(let j=Math.floor((p.z-6000)/TILE);j<=Math.floor((p.z+6000)/TILE);j++) {
          const key='v'+i+'-'+j;
          if(atlas.sources.has(key) && !atlas.tiles.has(key))pending.push(atlas.load(key));
        }
      if(pending.length) {
        this.waiting=true;
        Promise.allSettled(pending).finally(()=>{this.waiting=false;});
      }
    }
    const until=performance.now()+(world.low?1:1.8);
    for(let n=0;n<18 && this.queue.length;n++) {
      const {i,j,id}=this.queue.pop();
      drawCell(near,atlas,i,j);
      this.drawn.add(id);
      if(performance.now()>until)break;
    }
    if (!this.queue.length) near.upload=0;
    near.flush(now);
  }
  dispose() {
    if(!this.flight)return;
    this.restore();
    for(const layer of [this.near,this.far]) {
      layer.map.dispose();
      layer.g.canvas.width=layer.g.canvas.height=1;
    }
    this.drawn.clear();this.queue.length=0;
    this.overview=this.flight=null;
  }
}
