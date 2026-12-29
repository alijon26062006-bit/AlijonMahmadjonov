// Body finishing in the existing part frames. Units in this file are metres.
// Keep paint, baked AO and the original UV splits, including opening panels.
const steel = [.49,.53,.57,.22,.91], trim = [.011,.014,.018,.37,.12];
const seam = [.004,.005,.007,.7,.04], satin = [.086,.096,.11,.26,.75];
const paint = [.95,.95,.95,.21,.25,1];
const white = {patrol:[.17,.8],nexia:[.86,.52],cls63:[.93,.97]};
const sub = (a,b) => a.map((v,i)=>v-b[i]);
const cross = ([x,y,z],[a,b,c]) => [y*c-z*b,z*a-x*c,x*b-y*a];
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const unit = v => { const m = Math.hypot(...v)||1; return v.map(x=>x/m); };
const vec = (v,i) => v.slice(i*3,i*3+3);

// Join the lighting across co-located vertices only. On the X5 the source
// normals are per-face, so use corner angles to avoid bias from split quads.
function smooth(panels, degrees, faceted) {
  const groups = new Map(), limit = Math.cos(degrees*Math.PI/180);
  for (const p of panels) {
    const {pos,nor,fx,ix} = p, weights = new Float32Array(pos.length/3);
    if (faceted) for (let k=0; k<ix.length; k+=3) {
      const t = ix.slice(k,k+3);
      if (fx[2*t[0]]<.5) continue;
      const points = t.map(i=>vec(pos,i));
      for (let c=0; c<3; c++) {
        const a = sub(points[(c+1)%3],points[c]), b = sub(points[(c+2)%3],points[c]);
        weights[t[c]] += Math.atan2(Math.hypot(...cross(a,b)),dot(a,b));
      }
    }
    for (let i=0; i<weights.length; i++) {
      if (fx[2*i]<.5 || fx[2*i+1]>.5) continue;
      const key = vec(pos,i).map(x=>Math.round(x*2000)).join('/');
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push({nor,i,n:unit(vec(nor,i)),w:weights[i]||1});
    }
  }
  for (const group of groups.values()) if (group.length>1) {
    for (const {nor,i,n} of group) {
      const sum = [0,0,0];
      for (const v of group) if (dot(v.n,n)>limit) {
        for (let j=0;j<3;j++) sum[j]+=v.n[j]*v.w;
      }
      const normal = unit(sum);
      for (let j=0;j<3;j++) nor[3*i+j]=normal[j];
    }
  }
}

// Project a line of trim onto the skin from outside, in the side elevation.
// Do not project over gaps in the sheet metal or up onto a mirror.
function surface(panels,side,half) {
  const faces = [];
  for (const {pos,ix} of panels) {
    for (let k=0;k<ix.length;k+=3) {
      const [[x,y,z],[x1,y1,z1],[x2,y2,z2]] = ix.slice(k,k+3).map(i=>vec(pos,i));
      if (side*x<half*.61 || side*x>half+.025 || Math.abs(z)>1.8) continue;
      const d = (y1-y)*(z2-z)-(y2-y)*(z1-z);
      if (Math.abs(d)<1e-9) continue;
      faces.push({ylo:Math.min(y,y1,y2), yhi:Math.max(y,y1,y2), zlo:Math.min(z,z1,z2), zhi:Math.max(z,z1,z2),
        a:(z2-z)/d,b:(y-y2)/d,c:(z-z1)/d,e:(y1-y)/d,x,y,z,dx:x1-x,ex:x2-x});
    }
  }
  return (z,y) => {
    let best = 0;
    for (const q of faces) {
      if (y<q.ylo||y>q.yhi||z<q.zlo||z>q.zhi) continue;
      const u=q.a*(y-q.y)+q.b*(z-q.z), v=q.c*(y-q.y)+q.e*(z-q.z);
      if (u>=0 && v>=0 && u+v<=1) best=Math.max(best,side*(q.x+q.dx*u+q.ex*v));
    }
    return best;
  };
}

function builder(part,uv) {
  const vertex = (q,n,m) => {
    const i = part.pos.length/3;
    part.pos.push(...q); part.nor.push(...n); part.rgba.push(m[0],m[1],m[2],1);
    part.rm.push(m[3],m[4]); part.fx.push(m[5]||0,0); part.uv.push(...uv);
    return i;
  };
  // Closed cross-sections. The two end caps have their own normals.
  function loft(rings,mat,closed=false) {
    const n=rings[0].length, last=rings.length-1;
    const center=row=>row.reduce((a,q)=>a.map((x,i)=>x+q[i]/n),[0,0,0]);
    const mid=rings.map(center);
    function tri(a,b,c) {
      const A=vec(part.pos,a),N=cross(sub(vec(part.pos,b),A),sub(vec(part.pos,c),A));
      if (dot(N,vec(part.nor,a))>=0) part.ix.push(a,b,c);
      else part.ix.push(a,c,b);
    }
    const rows = rings.map((ring,i)=>ring.map((q,j)=>{
      const t = sub(ring[(j+1)%n],ring[(j+n-1)%n]);
      const l = sub(rings[i<last?i+1:closed?0:last][j],rings[i?i-1:closed?last:0][j]);
      let normal = unit(cross(t,l));
      if (dot(normal,sub(q,mid[i]))<0) normal=normal.map(x=>-x);
      return vertex(q,normal,mat);
    }));
    for (let i=0;i<last+(closed?1:0);i++) {
      const a=rows[i],b=rows[(i+1)%rows.length];
      for (let j=0;j<n;j++) {
        const k=(j+1)%n;
        tri(a[j],a[k],b[k]); tri(a[j],b[k],b[j]);
      }
    }
    if (!closed) for (const i of [0,last]) {
      const axis=unit(sub(mid[i],mid[i?i-1:1]));
      const row=rings[i].map(q=>vertex(q,axis,mat));
      for(let j=2;j<n;j++)tri(row[0],row[j-1],row[j]);
    }
  }
  function bar(points,material,width,height=width,count=6,closed=false,axis=null) {
    loft(points.map(([x,y,z,r=1],i)=>{
      const last=points.length-1;
      const a=points[i?i-1:closed?last:0], b=points[i===last?closed?0:last:i+1];
      const dir=unit(sub(b.slice(0,3),a));
      const v=unit(cross(dir,axis||(Math.abs(dir[0])<.91?[1,0,0]:[0,0,1]))),u=cross(v,dir);
      return Array.from({length:count},(_,j)=>{
        const t=j*Math.PI*2/count;
        return [x,y,z].map((q,k)=>q+r*(width*Math.cos(t)*u[k]+height*Math.sin(t)*v[k]));
      });
    }),material,closed);
  }
  return {bar,loft};
}

// Each polyline follows a visible panel break or the lower edge of the glass.
// The front and rear sections of the belt must stay on separate meshes.
const details = {
  w124:{belt:[[-.81,.888],[.352,.898],[.372,.898],[.76,.909],[1.054,.918]],
    mould:[[-.835,.521],[.352,.513],[.375,.513],[1.005,.514]], handles:[[.217,.811]]},
  passat:{belt:[[-.685,.962],[.195,.987],[.222,.988],[.715,1.000],[1.283,1.003]],
    handles:[[.045,.867],[1.025,.907]], back:[[1.204,1.003],[1.18,.93],[1.126,.763],[1.038,.704],[.943,.612],[.868,.43],[.836,.354]]},
  g463:{handles:[[-.049,1.117],[.864,1.12]],belt:[[-.696,1.206],[.081,1.206],[.216,1.206],[1.035,1.206]]},
  w222:{belt:[[-.799,.936],[.109,.98],[.257,.99],[.932,.999],[1.342,1.00]],
    back:[[1.39,1.005],[1.36,.932],[1.306,.838],[1.23,.768],[1.124,.71],[1.034,.6],[.98,.402]],
    front:[[.127,.985],[.150,.873],[.169,.704],[.178,.454],[.157,.359]]},
  rrs:{back:[[1.383,1.192],[1.354,1.062],[1.236,.919],[1.092,.797],[.99,.634],[.938,.453]]},
  patrol:{back:[[1.327,1.257],[1.33,1.163],[1.302,1.032],[1.211,.901],[1.086,.798],[1.012,.629],[.977,.493]],
    front:[[.208,1.248],[.21,.92],[.206,.52]]},
  tucson:{back:[[1.312,1.194],[1.292,1.087],[1.258,.941],[1.135,.801],[1.014,.703],[.929,.556],[.89,.45]]},
  vaz2106:{belt:[[-.829,.963],[.026,.963],[.068,.963],[.943,.958]]},
  volga:{belt:[[-.746,.965],[-.054,.965],[.031,.965],[.892,.964]]},
  e34:{belt:[[-.681,.922],[.137,.916],[.26,.925],[1.125,.949]]},
  nexia:{belt:[[-.714,.924],[.173,.928],[.248,.928],[1.091,.931]]},
  x5:{back:[[1.32,1.198],[1.31,1.123],[1.262,.995],[1.171,.87],[1.033,.727],[.958,.586],[.935,.45]]}
};

function flank(id,s,parts,side) {
  const cfg=details[id], door=side<0?parts.dl:parts.dr;
  const uv=white[id]||[.985,.985], front=builder(door,uv), rear=builder(parts.body,uv);
  const sample=surface([door,parts.body],side,s.w/2);
  function line(panel,path,material,r,offset=.0015) {
    const pts=[];
    for (let i=1;i<path.length;i++) {
      const [a,b]=path[i-1], [c,d]=path[i];
      const n=Math.ceil(Math.hypot(c-a,d-b)/.036);
      for (let k=i===1?0:1;k<=n;k++) {
        const z=a+(c-a)*k/n,y=b+(d-b)*k/n,x=sample(z,y);
        if (x>s.w*.37 && x<s.w*.515) pts.push([x,y,z]);
      }
    }
    if (pts.length<2) return;
    // Ignore isolated hits on the interior or on top of the door handle.
    for (let i=1;i<pts.length-1;i++) {
      const center=(pts[i-1][0]+pts[i+1][0])/2;
      if (Math.abs(pts[i][0]-center)>.013) pts[i][0]=center;
    }
    const points=pts.map(([x,y,z])=>[side*(x+offset),y,z]);
    panel.bar(points,material,r,r,6);
  }
  if (cfg.back) line(rear,cfg.back,seam,.00265);
  if (cfg.front) line(front,cfg.front,seam,.00265);
  for (const [type,path] of [['belt',cfg.belt],['mould',cfg.mould]]) if (path) {
    for (const [mesh,p] of [[front,path.slice(0,2)],[rear,path.slice(2)]]) {
      line(mesh,p,trim,type==='belt' ? .0075 : .012,.002);
      if (id!=='g463' && id!=='nexia') line(mesh,p.map(([z,y])=>[z,y+.003]),steel,.0038,.009);
    }
  }
  for (const [z,y] of cfg.handles||[]) {
    const x=sample(z,y), m=z>.6?rear:front;
    if (x<s.w*.37) throw Error('Handle on '+id);
    const p=(dz,dx,r=1)=>[side*(x+dx),y,z+dz,r];
    const long=id==='g463', wide=id==='w124';
    const handle = long?trim:wide?satin:paint;
    m.bar([p(-.087,.001,.25),p(-.074,.001,.84),p(0,.002),p(.073,.001,.87),p(.087,0,.3)],trim,.006,long ? .019 : .027,10);
    m.bar([p(-.098,-.005,.66),p(-.094,.012,1.12),p(-.08,.026),p(-.062,.032,.83),
      p(.045,.032,.87),p(.063,.028),p(.075,.012,1.12),p(.077,-.006)],handle,.012,long ? .015 : .014,10);
    m.bar([p(.077,-.006),p(.08,.023),p(.095,.023,.93),p(.099,-.005,.86)],long?trim:wide?steel:paint,.012,.015,8);
    if (wide) m.bar([p(-.076,.036,.4),p(-.057,.042),p(.043,.042),p(.059,.038,.4)],steel,.0035,.004);
    if (z<.6) m.bar([p(.088,.033),p(.088,.038)],steel,.005,.005,10);
  }
  if (id==='volga') {
    // Thin chrome sill moulding below the two doors.
    line(front,[[-.901,.35],[-.056,.35]],steel,.005);
    line(rear,[[.025,.35],[.763,.35]],steel,.005);
  }
}

// Use the driver's period-correct housing for the passenger mirror as well.
// Copy the connected shell and stalk only. Reverse winding after reflection.
function passengerMirror({dl,dr}) {
  const remap=new Map();
  const copy=i=>{
    if (remap.has(i)) return remap.get(i);
    const j=dr.pos.length/3;
    remap.set(i,j);
    for (const [k,n] of Object.entries({pos:3,nor:3,rgba:4,rm:2,uv:2,fx:2})) {
      const data=dl[k].slice(i*n,i*n+n);
      if (k==='pos'||k==='nor') data[0]*=-1;
      dr[k].push(...data);
    }
    return j;
  };
  for (let k=0;k<dl.ix.length;k+=3) {
    const t=dl.ix.slice(k,k+3), points=t.map(i=>vec(dl.pos,i));
    if (points.every(([x,y,z])=>x<-.717 && z>-.89 && z<-.628 && y>.908 && y<1.119)
        && points.some(([x])=>x<-.741)) {
      const [a,b,c]=t.map(copy);
      dr.ix.push(a,c,b);
    }
  }
  if (!remap.size) throw Error('Missing mirror source');
}

// Dark B-pillar appliqué on S-Class glass surround. Keep the moving side separate.
function pillar(p) {
  const ids=new Map();
  for (let k=0;k<p.ix.length;k+=3) {
    const tri=p.ix.slice(k,k+3);
    if (!tri.every(i=>{
      const [x,y,z]=vec(p.pos,i);
      return Math.abs(x)>.59 && y>.984 && y<1.362 && z>.078 && z<.301;
    })) continue;
    for (let t=0;t<3;t++) {
      const i=tri[t];
      if (!ids.has(i)) {
        ids.set(i,p.pos.length/3);
        p.pos.push(...vec(p.pos,i)); p.nor.push(...vec(p.nor,i));
        p.rgba.push(.012,.015,.021,p.rgba[i*4+3]); p.rm.push(.17,.25);
        p.fx.push(0,0); p.uv.push(.985,.985);
      }
      p.ix[k+t]=ids.get(i);
    }
  }
}

// Recessed brackets bridge the depth between the body and the dynamic number.
// The G-Class has the factory mounting point in the bumper below the spare.
const bracket = {
  x5:[.123,.024], w222:[.081,.065], nexia:[.11,.021], volga:[.08,.053],
  patrol:[.097,.028], w124:[.028,.061], g463:[.021,.063],
  tesla:[.04,.038], tucson:[.051,.034], vaz2106:[.052,.031]
};
function plateRim(id,s,parts,uv) {
  (s.pl||[]).forEach((p,i)=>{
    if (!p) return;
    const [y,z,a]=p, dir=i?1:-1;
    const frame=builder(i && s.pt && parts.trunk ? parts.trunk : parts.body,uv);
    const pts=[];
    for (let q=0;q<4;q++) for (let j=0;j<=3;j++) {
      const t=(q+j/3)*Math.PI/2, c=Math.cos(t), d=Math.sin(t);
      const x=((q===0||q===3) ? .253 : -.253)+.011*c, v=(q<2 ? .05 : -.05)+.011*d;
      pts.push([dir*x,y+v*Math.cos(a),z-dir*v*Math.sin(a)]);
    }
    frame.bar(pts,trim,.005,.005,6,true,[0,Math.sin(a),dir*Math.cos(a)]);
    const depth=bracket[id]?.[i]||.031;
    const section=(d,scale)=>pts.map(([x,v,w])=>[x*scale,y+(v-y)*scale-d*Math.sin(a),z+(w-z)*scale-dir*d*Math.cos(a)]);
    frame.loft([section(depth,.89),section(.009,.995),section(.003,.992)],trim);
  });
}

// Local XY is the plane of the badge, +Z points towards the viewer.
// The lettering and brightwork share the same shader as the cast metal.
function insignia(mesh,point,radius,brand) {
  const {bar,loft}=mesh;
  const P=(x,y,z)=>point(x*radius,y*radius,z*radius);
  const axis=unit(sub(P(0,0,1),P(0,0,0)));
  function ring(z,r,aspect=1,n=24) {
    return Array.from({length:n},(_,i)=>P(r*Math.cos(i*Math.PI*2/n),r*aspect*Math.sin(i*Math.PI*2/n),z));
  }
  function stroke(pts,w) {
    bar(pts.map(([x,y])=>P(x,y,.11)),steel,w*radius,w*radius,6,false,axis);
  }
  if (brand==='lada') {
    const frame=(z,k)=>[[-.71,1],[.71,1],[.69,-.58],[.51,-.91],[0,-1.08],[-.51,-.91],[-.69,-.58]].map(([x,y])=>P(x*k,y*k,z));
    loft([frame(-.31,1),frame(.015,1)],steel);
    loft([frame(.022,.878),frame(.069,.88)],[.28,.006,.008,.21,.33]);
    stroke([[-.48,-.24],[-.31,-.51],[.29,-.51],[.48,-.21]],.072);
    stroke([[.08,-.45],[.08,.66],[-.23,.56]],.077);
    stroke([[.08,.25],[-.28,.10],[-.31,-.11],[.29,.14],[.16,.38]],.065);
    return;
  }
  const ratio={toyota:.68,nissan:1,hyundai:.62,range:.54,daewoo:.54}[brand]||1;
  loft([ring(-.24,.92,ratio),ring(.008,.99,ratio)],trim);
  bar(ring(.09,.94,ratio),steel,.064*radius,.064*radius,6,true,axis);
  if (brand==='vw') {
    stroke([[-.76,.53],[-.39,-.73],[0,-.075],[.39,-.73],[.76,.53]],.105);
    stroke([[-.38,.8],[0,.184],[.38,.8]],.11);
  } else if (brand==='toyota') {
    bar(ring(.107,.29,1.94,16),steel,.055*radius,.055*radius,6,true,axis);
    stroke([[-.78,.32],[-.62,.16],[-.27,.06],[.27,.06],[.62,.16],[.78,.32]],.056);
  } else if (brand==='hyundai') {
    stroke([[-.67,-.34],[-.24,.49]],.102); stroke([[.67,.34],[.24,-.49]],.105);
    stroke([[-.46,-.12],[.46,.12]],.107);
  } else if (brand==='daewoo') {
    for (const d of [-1,1]) stroke([[.84*d,.22],[.45*d,.19],[.21*d,.05],[.13*d,-.38]],.086);
  } else if (brand==='range') {
    for (const d of [-1,1]) stroke([[-.46,d*.135],[.46,d*.135]],.066);
  } else if (brand==='nissan') {
    stroke([[-1,0],[1,0]],.203);
    for(let j=-2;j<=2;j++)bar([P(.27*j,-.092,.306),P(.27*j,.092,.306)],satin,radius*.044);
  }
}

// These cars used the same three bare spokes. Model the pad and controls in
// the steering-column basis so that the stock pivot and hand positions stay fixed.
const hubs={
  corolla:['toyota',.067,.042,.021],nexia:['daewoo',.065,.046,.021],
  passat:['vw',.063,.059,.024],amarok:['vw',.062,.052,.024],
  patrol:['nissan',.069,.058,.024],tucson:['hyundai',.069,.054,.026],rrs:['range',.067,.057,.025]
};
function steering(id,s,part,uv) {
  const [brand,w,h,r]=hubs[id], [x,y,z,,a,b]=s.sw;
  const D=id==='amarok'?.035:.023, controls=['rrs','tucson','patrol','amarok'].includes(id);
  const P=(u,v,t)=>[x+u,y+b*v+a*t,z-a*v+b*t];
  const mesh=builder(part,uv), {bar,loft}=mesh;
  function pad(cx,cy,width,height,depth,mat) {
    const profile=(f,q)=>Array.from({length:24},(_,i)=>{
      const t=Math.PI*i/12, rounded=v=>Math.sign(v)*Math.abs(v)**.55;
      return P(cx+width*rounded(Math.cos(t))*f,cy+height*rounded(Math.sin(t))*f,q);
    });
    loft([profile(.96,depth-.022),profile(1,depth-.008),profile(.96,depth-.002),profile(.85,depth)],mat);
  }
  const leather=[.029,.027,.027,.62,.025];
  pad(0,-.003,w+.004,h+.004,D-.005,trim);
  pad(0,-.003,w,h,D,leather);
  insignia(mesh,(u,v,t)=>P(u,v+.003,D+t+.003),r,brand);
  if (!controls) return;
  for (const side of [-1,1]) {
    pad(side*.1,.002,.035,.026,D-.005,satin);
    pad(side*.1,.002,.032,.023,D-.003,trim);
    for (const height of [-.009,.009]) {
      bar([P(side*.079,height,D),P(side*.121,height,D)],leather,.0055,.007,8,false,[0,a,b]);
      bar([P(side*.095,height,D+.006),P(side*.106,height,D+.006)],steel,.0016);
    }
  }
}
function emblems(id,parts,uv) {
  const front={passat:[.644,-2.294,.075,.811,'vw'],vaz2106:[.685,-1.984,.046,-.34,'lada'],
    vaz2107:[.728,-2.036,.045,-.219,'lada'],nexia:[.638,-2.116,.052,.23,'daewoo']}[id];
  if (!front) return;
  const [y,z,r,k,mark]=front;
  const c=1/Math.hypot(1,k);
  dual(builder(parts.body,uv),y,z,r,k,c,mark,-1);
  if (id==='passat') dual(builder(parts.trunk,uv),.868,2.251,.049,.121,.993,'vw',1);
  function dual(panel,h,d,r,k,c,brand,side) {
    insignia(panel,(u,v,t)=>[side*u,h+c*(v+k*t),d+side*c*(t-k*v)],r,brand);
  }
}

export function body(id,s,parts,extras) {
  if (id!=='cls63') {
    const panels=['body','dr','dl','hood','trunk'].map(k=>parts[k]).filter(Boolean);
    smooth(panels,id==='x5'?46:23,id==='x5');
    if (id==='volga') extras.frontHinge=[.837,-.927];
    if (id==='vaz2106') passengerMirror(parts);
    if (id==='w222') for (const p of [parts.dl,parts.dr,parts.body]) pillar(p);
    const uv=white[id]||[.985,.985];
    if (hubs[id]) steering(id,s,parts.steer,uv);
    emblems(id,parts,uv);
    if (details[id]) for (const side of [-1,1]) flank(id,s,parts,side);
    if (id==='g463') extras.plateMounts=[s.pl[0],[.493,2.091,0]];
    plateRim(id,extras.plateMounts ? {...s,pl:extras.plateMounts}:s,parts,white[id]||[.985,.985]);
  }
}
