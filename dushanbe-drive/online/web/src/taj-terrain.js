// Same grid density, skirts and linear colours as the original landscape.
// Generate one row at a time so a new height tile never blocks a whole frame.
import * as T from 'three';
import { clamp } from './taj-data.js';

const ground=[[10,60,0],[50,78,9],[250,79,11],[1000,48,15]];
const sky=[[100,42,0],[500,60,6],[1000,64,27]];
const [grass,stone,rock,snow]=[0x8b955e,0x998269,0x958d81,0xeff7ff].map(c=>new T.Color(c).toArray());
const blend=(a,b,t)=>a+(b-a)*t;
function add(a,i,x,y,z) {
  a[i]+=x;a[i+1]+=y;a[i+2]+=z;
}

function* grid(w,x,z,[step,r,inner],revision) {
  const x0=Math.floor(x/step)*step, z0=Math.floor(z/step)*step, n=2*r+1;
  const pos=new Float32Array(n*n*3), col=new Float32Array(n*n*3);
  const normal=new Float32Array(n*n*3), prev=new Float64Array(n);
  const indices=new Uint16Array(6*((n-1)**2-4*inner*inner));
  let low=Infinity, high=-Infinity, f=0;
  for(let j=-r;j<=r;j++) {
    const pz=z0+j*step, shift=Math.cos(pz*.006), shade=Math.cos(pz*.009)*.06;
    let left=0;
    for(let i=-r;i<=r;i++) {
      const k=(j+r)*n+i+r, h3=3*k, px=x0+i*step;
      const h=w.atlas.ground(px,pz);
      const slope=Math.max(i===-r?0:Math.abs(h-left),j===-r?0:Math.abs(h-prev[i+r]))/step;
      left=prev[i+r]=h;
      const mix=Math.sin(px*.003+shift)*.18+shade;
      const m=clamp(.14+mix+Math.abs(h-1300)*.00035,0,1);
      const b=clamp(slope*2.3+(h-2500)/1650,0,1);
      const s=clamp((h-3970)/630+mix-Math.max(0,slope-.22),0,1);
      for(let c=0;c<3;c++)col[h3+c]=blend(blend(blend(grass[c],stone[c],m),rock[c],b),snow[c],s);
      const drop=Math.max(Math.abs(i),Math.abs(j))===r?step*1.6:0;
      pos[h3]=i*step;pos[h3+1]=h-drop;pos[h3+2]=j*step;
      low=Math.min(low,pos[h3+1]);high=Math.max(high,pos[h3+1]);
      if(i===-r || j===-r || Math.max(Math.abs(i-.5),Math.abs(j-.5))<inner)continue;
      const a=k-n-1,d=k-n;
      indices[f++]=a;indices[f++]=k-1;indices[f++]=k;
      indices[f++]=a;indices[f++]=k;indices[f++]=d;
      // Area-weighted face normals for the two triangles of a square.
      const ha=pos[a*3+1],hb=pos[h3-2],hc=pos[h3+1],hd=pos[d*3+1];
      const u=(hb-hc)*step,v=(ha-hb)*step,t=step*step;
      add(normal,a*3,u,t,v);add(normal,h3-3,u,t,v);add(normal,h3,u,t,v);
      const l=(ha-hd)*step,q=(hd-hc)*step;
      add(normal,a*3,l,t,q);add(normal,h3,l,t,q);add(normal,d*3,l,t,q);
    }
    yield;
  }
  for(let start=0;start<normal.length;start+=3*n) {
    for(let i=start;i<start+3*n;i+=3) {
      const a=normal[i],b=normal[i+1],c=normal[i+2];
      const k=1/(Math.sqrt(a*a+b*b+c*c)||1);
      normal[i]=a*k;normal[i+1]=b*k;normal[i+2]=c*k;
    }
    yield;
  }
  const g=new T.BufferGeometry();
  g.setIndex(new T.BufferAttribute(indices,1));
  g.setAttribute('position',new T.BufferAttribute(pos,3));
  g.setAttribute('color',new T.BufferAttribute(col,3));
  g.setAttribute('normal',new T.BufferAttribute(normal,3));
  const mat=step===10?w.mat.road:w.mat.hill;
  if(mat.userData.paving) {
    g.setAttribute('layer',new T.BufferAttribute(new Uint8Array(n*n).fill(19),1));
    g.setAttribute('uv',new T.BufferAttribute(new Float32Array(n*n*2),2));
  }
  g.boundingSphere=new T.Sphere(new T.Vector3(0,(low+high)/2,0),Math.hypot(step*r,step*r,(high-low)/2));
  const group=new T.Mesh(g,mat);
  group.position.set(x0,0,z0);group.receiveShadow=true;
  return {group,x,z,step,revision};
}

function remove(q) {
  q.group.removeFromParent();
  q.group.geometry.dispose();
}
function cancel(w) {
  w.gridJob?.return();w.gridJob=null;
  w.staged?.forEach(remove);w.staged=null;
}
export function disposeTerrain(w) {
  cancel(w);w.hills.forEach(remove);w.hills=[];
}

export function updateTerrain(w,p,aerial,all=false) {
  const layout=aerial?sky:ground;
  if(layout!==w.layout) {
    cancel(w);w.layout=layout;
    // Switch flight/road layouts together to avoid showing gaps between rings.
    if(w.hills.length && w.hills[0].step!==layout[0][0])w.staged=[];
  }
  const target=w.staged || w.hills;
  const end=performance.now()+1.6;
  const revision=w.atlas.heightRevision;
  do {
    if(!w.gridJob) {
      let i=target.length;
      if(i>=layout.length) {
        i=target.findIndex((q,j)=>(j<3 && q.revision!==revision) ||
          (p.x-q.x)**2+(p.z-q.z)**2>(q.step*10)**2);
        if(i<0)return;
      }
      w.gridSlot=i;
      w.gridJob=grid(w,p.x,p.z,layout[i],revision);
    }
    const result=w.gridJob.next();
    if(!result.done)continue;
    w.gridJob=null;
    if(target[w.gridSlot])remove(target[w.gridSlot]);
    target[w.gridSlot]=result.value;
    if(!w.staged)w.root.add(result.value.group);
    else if(target.length===layout.length) {
      w.hills.forEach(remove);
      w.hills=target;w.staged=null;
      for(const q of target)w.root.add(q.group);
    }
  } while(all || performance.now()<end);
}
