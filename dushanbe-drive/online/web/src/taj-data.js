// Continuous national map. Metres in a transverse Mercator projection (71° E).
// Rendering uses nearby origins so tyres and lane markings do not jitter in the Pamirs.
const R = 6371008.8, rad = Math.PI / 180;
export const TILE = 20000, CELL = 500;
export const clamp = (a, l, h) => Math.min(h, Math.max(l, a));
export const dist = (a, b) => Math.hypot(a.x - b.x, a.z - b.z);
export function project(lon, lat) {
  const l = (lon - 71) * rad, b = lat * rad;
  return { x: 400000 + R * Math.atanh(Math.cos(b) * Math.sin(l)),
    z: 270000 + R * (39 * rad - Math.atan2(Math.tan(b), Math.cos(l))) };
}
export function degrees({x,z}) {
  const a = (x - 400000) / R, b = 39 * rad + (270000 - z) / R;
  return [71 + Math.atan2(Math.sinh(a), Math.cos(b)) / rad, Math.asin(Math.sin(b) / Math.cosh(a)) / rad];
}

// Even/odd fill includes exclaves and handles holes. Index edges by kilometre of northing.
export class Border {
  constructor(rings) {
    this.rows = new Map();
    for (const ring of rings) for (let i = 2; i < ring.length; i += 2) {
      const edge = ring.slice(i-2,i+2);
      const a = Math.floor(edge[1]/1000), b = Math.floor(edge[3]/1000);
      for (let k=Math.min(a,b); k<=Math.max(a,b); k++) {
        if (!this.rows.has(k)) this.rows.set(k, []);
        this.rows.get(k).push(edge);
      }
    }
  }
  inside(x,z) {
    let ok = false;
    for (const [a,b,c,d] of this.rows.get(Math.floor(z/1000)) || []) {
      if ((b>z)!==(d>z) && x < a+(z-b)*(c-a)/(d-b)) ok = !ok;
    }
    return ok;
  }
  allows(x,z,u,v) {
    if (!this.inside(u,v)) return false;
    // A fast aeroplane may cross a narrow bend in a river and finish inside again.
    for (let k=Math.floor(Math.min(z,v)/1000);k<=Math.floor(Math.max(z,v)/1000);k++) {
      for (const [a,b,c,d] of this.rows.get(k)||[]) {
        const den=(u-x)*(d-b)-(v-z)*(c-a);
        if (!den) continue;
        const t=((a-x)*(d-b)-(b-z)*(c-a))/den, f=((a-x)*(v-z)-(b-z)*(u-x))/den;
        if (t>0 && t<=1 && f>=0 && f<=1) return false;
      }
    }
    return true;
  }
}

// Fixed-size cell directory followed by individual records from tools/taj_map.py.
export function vectorTile(buffer) {
  const d=new DataView(buffer), cells=new Map();
  if (d.getUint32(0)!==0x544a4331) throw Error('Неверный формат карты');
  const n=d.getUint16(4,true);
  let start=6+6*n;
  for (let i=0;i<n;i++) {
    const m=d.getUint32(8+6*i,true);
    cells.set(d.getUint16(6+6*i,true),[start,start+m]);
    start+=m;
  }
  if (start!==buffer.byteLength) throw Error('Неполный участок карты');
  return (key, visit) => {
    const range=cells.get(key);
    if (!range) return;
    let at=range[0];
    const word=()=>{const v=d.getInt16(at,true);at+=2;return v};
    const full=()=>{const v=d.getInt32(at,true);at+=4;return v};
    while (at<range[1]) {
      const k=d.getUint8(at++), meta=word()&65535, count=word()&65535;
      let x=full(),z=full();
      const p=[x/4,z/4];
      for (let i=1;i<count;i++) {
        const dx=word();
        if (dx===-32768) { x=full(); z=full(); }
        else { x+=dx; z+=word(); }
        p.push(x/4,z/4);
      }
      visit(k,meta,p);
    }
    if (at!==range[1]) throw Error('Нарушены границы квартала');
  };
}

function sample(grid,n,x,z) {
  const a=clamp(Math.floor(x),0,n-2), b=clamp(Math.floor(z),0,grid.length/n-2);
  const i=a+b*n, dx=clamp(x-a,0,1), dz=clamp(z-b,0,1);
  return (grid[i]*(1-dx)+grid[i+1]*dx)*(1-dz)+(grid[i+n]*(1-dx)+grid[i+n+1]*dx)*dz;
}

export class Atlas {
  constructor(info, raster, read) {
    this.info=info; this.read=read;
    this.border=new Border(info.rings);
    this.raster=new Int16Array(raster);
    if (this.raster.length!==801*541 || info.version!==1) throw Error('Обновите карту');
    this.sources=new Set([...info.tiles.map(p=>'v'+p.join('-')), ...info.terrain.map(p=>'h'+p.join('-'))]);
    this.tiles=new Map(); this.loading=new Map(); this.revision=0; this.heightRevision=0;
    this.fields=[];
    this.places=info.places.map(([name,x,z,kind,alias,a,b,yaw])=>({name,x,z,kind,alias,a,b,yaw}));
  }
  async load(key) {
    if (!this.sources.has(key)) return;
    if (this.tiles.has(key)) {
      const v=this.tiles.get(key); this.tiles.delete(key); this.tiles.set(key,v); return;
    }
    if (this.loading.has(key)) return this.loading.get(key);
    const task=this.read(key).then(buffer=>{
      if (key[0]==='v') this.tiles.set(key,vectorTile(buffer));
      else {
        const d=new Int16Array(buffer);
        if (d.length!==201*201) throw Error('Неполные данные высот');
        for (let i=1;i<d.length;i++) if (i%201) d[i]+=d[i-1];
        this.tiles.set(key,d);
      }
      if(key[0]==='h')this.heightRevision++;
      while (this.tiles.size>28) {
        const oldest=this.tiles.keys().next().value;
        if(oldest[0]==='h')this.heightRevision++;
        this.tiles.delete(oldest);
      }
      this.revision++;
    }).finally(()=>this.loading.delete(key));
    this.loading.set(key,task);
    return task;
  }
  around(x,z,r=2200,sky=false) {
    const jobs=[];
    for (let i=Math.floor((x-r)/TILE);i<=Math.floor((x+r)/TILE);i++) {
      for (let j=Math.floor((z-r)/TILE);j<=Math.floor((z+r)/TILE);j++) {
        jobs.push(this.load('h'+i+'-'+j));
        if (!sky) jobs.push(this.load('v'+i+'-'+j));
      }
    }
    return Promise.all(jobs);
  }
  ready(x,z,sky) {
    const key=Math.floor(x/TILE)+'-'+Math.floor(z/TILE);
    return ['h','v'].every(s=>s==='v' && sky || !this.sources.has(s+key) || this.tiles.has(s+key));
  }
  cell(i,j,visit) {
    this.tiles.get('v'+Math.floor(i/40)+'-'+Math.floor(j/40))?.(i%40+j%40*40,visit);
  }
  height(x,z) {
    const tile=this.tiles.get('h'+Math.floor(x/TILE)+'-'+Math.floor(z/TILE));
    return tile?sample(tile,201,(x%TILE)/100,(z%TILE)/100):sample(this.raster,801,x/1000,z/1000);
  }
  ground(x,z) {
    const h=this.height(x,z);
    for (const r of this.fields) {
      if (Math.abs(x-r.x)>r.length+250 || Math.abs(z-r.z)>r.length+250) continue;
      const u=(x-r.x)*r.dx+(z-r.z)*r.dz, v=(x-r.x)*r.dz-(z-r.z)*r.dx;
      const d=Math.hypot(Math.max(0,-u,u-r.length),v);
      if (d<220) return h+(r.h-h)*clamp((220-d)/135,0,1);
    }
    return h;
  }
  nearest(x,z,limit=850) {
    let best=null, score=limit;
    const a=Math.floor(x/CELL), b=Math.floor(z/CELL), rad=Math.ceil((limit+440)/CELL);
    for (let j=b-rad;j<=b+rad;j++) for (let i=a-rad;i<=a+rad;i++) {
      this.cell(i,j,(kind,meta,p)=>{
        if (kind>11 || meta>>10&12) return;
        for (let k=2;k<p.length;k+=2) {
          const u=p[k-2],v=p[k-1], dx=p[k]-u,dz=p[k+1]-v;
          if(!dx && !dz)continue;
          const t=clamp(((x-u)*dx+(z-v)*dz)/(dx*dx+dz*dz||1),0,1);
          const tx=u+dx*t, tz=v+dz*t, d=Math.hypot(tx-x,tz-z)+kind*2;
          if (d<score && this.border.inside(tx,tz)) {
            // Start on the right of a two-way street, clear of the painted median.
            const width=(meta&1023)*.1, yaw=Math.atan2(dx,-dz);
            const side=kind<=7 && !(meta>>10&1) && width>=5.4 ? width/4 : 0;
            const ax=tx+Math.cos(yaw)*side,az=tz+Math.sin(yaw)*side;
            const ok=!side || this.border.allows(tx,tz,ax,az);
            score=d; best={x:ok?ax:tx,z:ok?az:tz,yaw,kind};
          }
        }
      });
    }
    return best;
  }
}

// OSM runway ways near civilian airfields. A game spawn does not indicate
// that a real field is open to traffic. Use the same end coordinates as the model.
const runways = {
  181728354:['Душанбе','DYU'], 229290075:['Худжанд','LBD'],
  32620178:['Куляб','TJU'], 24988179:['Бохтар','KQT'],
  32622970:['Хорог','Хоруғ'], 194584181:['Пенджикент','Панҷакент'],
  30922719:['Мургаб','Мурғоб'],80007635:['Гарм','Ғарм']
};
export function airports(atlas) {
  const fields=[];
  for (const [id,x,z,a,b] of atlas.info.airports) {
    if (!runways[id]) continue;
    const length=Math.hypot(a-x,b-z), dx=(a-x)/length, dz=(b-z)/length;
    const [city,alias]=runways[id];
    fields.push({name:'Аэропорт · '+city,city,alias,kind:9,id,x,z,dx,dz,length,
      yaw:Math.atan2(dx,-dz),h:atlas.height((x+a)/2,(z+b)/2)});
  }
  return fields.sort((a,b)=>a.id===181728354?-1:b.id===181728354?1:a.name.localeCompare(b.name,'ru'));
}
export function onStrip(field,x,z) {
  const u=(x-field.x)*field.dx+(z-field.z)*field.dz;
  return u>=0 && u<=field.length && Math.abs((x-field.x)*field.dz-(z-field.z)*field.dx)<22;
}
export function parked(r) {
  return {x:r.x+r.dx*96,z:r.z+r.dz*96,y:r.h+.18,yaw:r.yaw,speed:0,throttle:0,pitch:0,bank:0,air:false,spin:0};
}

// Arcade flight controls. The amount of simulated time is increased only in cruise.
// Test the entire segment against the border, including each accelerated substep.
export function fly(p,key,dt,atlas,notify) {
  const surface=atlas.ground(p.x,p.z), agl=p.y-surface;
  p.throttle=clamp(p.throttle+(key.gas-key.brake)*dt*.65,0,1);
  const target=p.throttle*(p.air?125:78);
  p.speed+=clamp(target-p.speed,-(p.air?11:key.brake?16:4)*dt,9*dt);
  p.speed=Math.max(0,p.speed);
  const turn=key.right-key.left;
  p.bank+=((p.air?turn*.78:0)-p.bank)*Math.min(1,dt*3.8);
  p.yaw+=(p.air?Math.sin(p.bank)*.51:turn*clamp(p.speed*.15,0,.74))*dt;
  p.spin+=dt*(4+p.throttle*105);
  if (!p.air && p.speed>32 && key.up) { p.air=true;p.pitch=.14; }
  if (p.air) {
    const tilt=p.speed<28?-.24:(key.up-key.down)*.43;
    p.pitch+=(tilt-p.pitch)*Math.min(1,dt*2.4);
  }
  const d=p.speed*dt*Math.cos(p.pitch), x=p.x+Math.sin(p.yaw)*d,z=p.z-Math.cos(p.yaw)*d;
  if (!atlas.border.allows(p.x,p.z,x,z)) {
    p.yaw+=Math.PI;p.bank=0;notify('Граница Таджикистана · разворот');
    if(!p.air) p.speed=p.throttle=0;
    return false;
  }
  if(!atlas.ready(x,z,agl>760)) return false;
  const h=atlas.ground(x,z)+.18;
  let y=p.air?p.y+p.speed*dt*Math.sin(p.pitch):h;
  if(y>9000) y=Math.max(h,9000);
  if(p.air && y<=h) {
    if(p.pitch<-.2 || Math.abs(p.bank)>.32 || p.speed>62 || !atlas.fields.some(r=>onStrip(r,x,z))) {
      notify('Рельеф впереди · набор высоты');p.pitch=.34;p.throttle=1;p.speed=Math.max(42,p.speed);
      y=h+Math.max(3,agl);
    } else {
      p.air=false;p.pitch=p.bank=p.throttle=0;y=h;notify('Посадка · тормозите до остановки');
    }
  }
  p.x=x;p.z=z;p.y=y;
  return true;
}
