// Optical inserts for the close-up meshes only. Measurements below are metres
// in the car frame. Preserve the original lamp outlines, indicators and seals.
const black = [.014,.019,.023,.26,.38,0], nickel = [.41,.46,.51,.19,.87,0];
const ice = [.65,.79,.96,.13,.13,1.2], warm = [.76,.71,.57,.19,.29,1];
const reds = [.74,.021,.014,.13,.13,2];
const clear = [.52,.52,.48,.22,.22,9], amber = [.81,.226,.019,.19,.15,0];
const chips = { patrol:[.17,.8], nexia:[.86,.52], cls63:[.93,.97] };

// Depth of the visible cover, including lenses carried by a lifting tailgate.
// Intersect in XY, then evaluate each sampled point on the actual curved surface.
function envelope(parts, side, dir) {
  const faces = [];
  for (const name of ['body','glass',dir < 0 ? 'hood' : 'trunk']) {
    const p = parts[name];
    if (!p) continue;
    const {pos,ix} = p;
    for (let i=0; i<ix.length; i+=3) {
      const a=3*ix[i], b=3*ix[i+1], c=3*ix[i+2];
      if (dir*pos[a+2]<1.34 || side*pos[a]<.14 || pos[a+1]<.36 || pos[a+1]>1.43) continue;
      const x=side*pos[a], y=pos[a+1], z=dir*pos[a+2];
      const bx=side*pos[b]-x, by=pos[b+1]-y, cx=side*pos[c]-x, cy=pos[c+1]-y;
      const area=bx*cy-cx*by;
      if (Math.abs(area)<1e-10) continue;
      faces.push({x,y,z,bx,by,cx,cy,bz:dir*pos[b+2]-z,cz:dir*pos[c+2]-z,area,
        l:x+Math.min(0,bx,cx),r:x+Math.max(0,bx,cx),d:y+Math.min(0,by,cy),u:y+Math.max(0,by,cy)});
    }
  }
  return (x,y) => {
    let z=0;
    for (const t of faces) {
      if (x<t.l || x>t.r || y<t.d || y>t.u) continue;
      const u=((x-t.x)*t.cy-(y-t.y)*t.cx)/t.area, v=((y-t.y)*t.bx-(x-t.x)*t.by)/t.area;
      if (u>=-1e-7 && v>=-1e-7 && u+v<=1.0000001) z=Math.max(z,t.z+u*t.bz+v*t.cz);
    }
    return z;
  };
}
function inserts(id, parts, side, dir) {
  const depth = envelope(parts,side,dir);
  const whiteUV = chips[id] || [.985,.985];
  function sheet(rows, part='body') {
    const p=parts[part] || parts.body, n=rows[0].length;
    const indices=[];
    for (let j=0;j<rows.length;j++) for(let i=0;i<n;i++) {
      const [x,y,z,m,nx=0,ny=0]=rows[j][i];
      if (z<1.35) return;
      const k=j*n+i;
      if (j && i) {
        const a=k-n-1,b=k-n,c=k-1;
        for (const [u,v,w] of [[a,b,c],[c,b,k]]) {
          const P=rows[Math.floor(u/n)][u%n], Q=rows[Math.floor(v/n)][v%n], R=rows[Math.floor(w/n)][w%n];
          const area=(Q[0]-P[0])*(R[1]-P[1])-(Q[1]-P[1])*(R[0]-P[0]);
          if (Math.abs(area)<1e-10) continue;
          // Do not bridge the edge of an open headlight bucket or panel gap.
          if (Math.max(P[2],Q[2],R[2])-Math.min(P[2],Q[2],R[2])>.052) continue;
          indices.push(u,...(area*side*dir>0 ? [v,w] : [w,v]));
        }
      }
    }
    if (!indices.length) return;
    const map=new Map(), verts=rows.flat();
    for(const i of indices) {
      const [x,y,z,m,nx=0,ny=0]=verts[i];
      // The seam and pole of each reflector share mesh vertices.
      const key=[x,y,z,nx,ny].map(a=>Math.round(a*1e7)).join(',');
      if(map.has(key)) { p.ix.push(map.get(key)); continue; }
      map.set(key,p.pos.length/3);
      p.ix.push(p.pos.length/3);
      const r=1/Math.hypot(nx,ny,1);
      p.pos.push(side*x,y,dir*z); p.nor.push(side*nx*r,ny*r,dir*r);
      p.rgba.push(m[0],m[1],m[2],1); p.uv.push(...whiteUV);
      p.rm.push(m[3],m[4]);p.fx.push(0,m[5]);
    }

  }
  // A turned bezel, dark gasket, reflector, and domed bulb. Vintage lamps have
  // warmer, larger reflectors with pressed flutes instead of a projector pupil.
  function lens(x,y,r,classic=false,aspect=1,surface=depth) {
    const projector = id==='e34' ? [.265,.27,.26,.13,.48,1] : [.148,.186,.236,.085,.43,1];
    // The C218 already has reflector geometry under its lens. Only the pupil
    // and its thin silver retaining ring need an insert.
    const rows = id==='cls63' ? [
      [0,.013,[.459,.552,.657,.10,.29,1],0],[.6,.008,projector,.64],
      [.79,.009,nickel,-.4],[1,.003,black,1.1]
    ] : classic ? [
      [0,.010, warm,0],[.21,.009,[.33,.29,.23,.16,.61,1],-.2],
      [.55,.006,[.63,.64,.63,.18,.54,1],-.51],[.82,.006,[.23,.26,.3,.15,.6,1],-.8],
      [.88,.007,black,.33],[.95,.007,nickel,.58],[1,.002,black,1.2]
    ] : [
      [0,.013,[.459,.552,.657,.10,.29,1],0],[.42,.011,projector,.51],
      [.62,.007,[.036,.061,.10,.10,.46,1],.86],[.70,.008,nickel,-.52],
      [.82,.009,[.54,.59,.65,.23,.82,0],.48],[.91,.006,black,.8],[1,.002,black,1.3]
    ];
    const n=id==='cls63' ? 10 : r>.06 ? 24:16;
    sheet(rows.map(([k,d,m,tilt])=>Array.from({length:n+1},(_,i)=>{
      const a=i*Math.PI*2/n, u=Math.cos(a),v=Math.sin(a);
      const xx=x+r*aspect*k*u,yy=y+r*k*v;
      return [xx,yy,surface(xx,yy)+d,m,tilt*u,tilt*v];
    })));
    if (classic) for (let k=-3;k<=3;k++) {
      const xx=x+r*aspect*k*.217, h=r*Math.sqrt(.71-(k*.217)**2);
      sheet([-.002,.002].map(dx=>Array.from({length:7},(_,i)=>{
        const yy=y+h*(i/3-1), d=.013-.004*Math.abs(i/3-1);
        return [xx+dx,yy,surface(xx+dx,yy)+d,[.345,.376,.399,.19,.5,1],dx*215,.06];
      })));
    }
  }
  function strip(points,w,m,part='body',surface=depth,offset=.006) {
    const line=[];
    for (let i=1;i<points.length;i++) {
      const [x,y]=points[i-1], [X,Y]=points[i];
      const count=Math.ceil(Math.hypot(X-x,Y-y)/(id==='cls63' ? .024:.018));
      for(let k=0;k<count;k++)line.push([x+(X-x)*k/count,y+(Y-y)*k/count]);
    }
    line.push(points[points.length-1]);
    sheet([-1,0,1].map(k=>line.map(([x,y],i)=>{
      const a=line[Math.max(0,i-1)],b=line[Math.min(line.length-1,i+1)];
      const t=Math.atan2(b[1]-a[1],b[0]-a[0]),u=-Math.sin(t),v=Math.cos(t);
      const xx=x+u*k*w/2,yy=y+v*k*w/2;
      const mat=k? [m[0]*.48,m[1]*.48,m[2]*.48,m[3],m[4],m[5]]:m;
      return [xx,yy,surface(xx,yy)+offset-.002*Math.abs(k),mat,.31+u*k*.43,v*k*.43];
    })),part);
  }
  // Rectangular sealed-beam units. Alternating prisms break up a flat opaque
  // white surface, with a dipped beam reflector centred in each compartment.
  function fluted(a,b,y,h,surface=depth) {
    const n=2*Math.round((b-a)/.024);
    sheet([-1,-.67,0,.55,1].map(k=>Array.from({length:n+1},(_,i)=>{
      const u=i/n, x=a+(b-a)*u, yy=y+k*h/2, v=Math.sin(u*Math.PI);
      const c=(.19+v*.38)*(1-.48*Math.abs(k))*(i%2?.83:1);
      return [x,yy,surface(x,yy)+.005+.004*v*(1-k*k),[c,c*1.02,c*1.05,.19,.43,1],(i%2?-.22:.32),k*.55];
    })));
  }
  // Reflectors with swept edges. Each pair describes the lower and upper
  // bounds in the front projection, and the lens follows the bumper rake.
  function panel(bounds,surface,style,teeth=0) {
    const edge=teeth ? Array.from({length:teeth+1},(_,i)=>{
      const t=i/teeth;
      return bounds[0].map((v,k)=>v+(bounds[1][k]-v)*t);
    }) : bounds.flatMap((a,i)=>{
      if(i===0) return [a];
      const b=bounds[i-1], n=Math.ceil(Math.max(a[0]-b[0],a[2]-b[2])/.016);
      return Array.from({length:n},(_,j)=>a.map((v,k)=>b[k]+(v-b[k])*(j+1)/n));
    });
    const rows=style==='shell' ? [0,.25,.5,.75,1] : [0,.12,.4,.53,.82,.93,1];
    sheet(rows.map(t=>edge.map(([a,b,c,d],i)=>{
      const x=a+t*(c-a), y=b+t*(d-b), u=i/(edge.length-1);
      const z=surface(x,y), f=Math.sin(u*Math.PI)*Math.sin(t*Math.PI);
      const prism=i%2 ? 1:-1;
      const m=style==='signal' ? [.58+f*.31,.099+f*.15,.009,.17,.2,0]
        : style==='beam' ? [.17+.44*f,.188+.43*f,.21+.43*f,.17,.37,1]
        : [.039,.051,.068,.21,.42,0];
      return [x,y,z,m,.43+(teeth ? prism*.19 : u*.412),.32+(t-.5)*.92];
    })));
  }
  return {lens,strip,fluted,panel,depth};
}

// The imported covers share a material with window glass. Select clear
// polycarbonate for the covers only, leaving the tinted windows unchanged.
export function optics(id,_s,parts) {
  const g=parts.glass;
  if (g && ['tesla','tucson','vaz2106','w212'].includes(id)) {
    for(let i=0;i<g.pos.length/3;i++) {
      const y=g.pos[i*3+1], z=g.pos[i*3+2];
      if (z < -1.5 && y<1 || id==='tesla' && z>1.8 && y<1.02 || id==='tucson' && z>1.8 && y<1.2) g.fx[i*2]=1;
    }
  }
  const p=parts.body;
  if(id==='g463') {
    for (let i=0;i<p.fx.length;i+=2)
      if (p.fx[i+1]===1 && p.pos[i*1.5+2]>1.8 && p.pos[i*1.5+1]<.75) p.fx[i+1]=9;
  }
  for (const side of [-1,1]) {
    const {lens,fluted,strip,panel,depth}=inserts(id,parts,side,-1);
    const rear=inserts(id,parts,side,1).strip;
    const behindCover=(x,y)=>depth(x,y)-.018;
    function ribs(a,b,heights,width=.014,part='body',mat=reds,rise=0) {
      for(const h of heights) rear([[a,h],[b,h+rise]],width,mat,part);
    }
    switch(id) {
      case 'a4':
        lens(.497,.638,.044);
        lens(.632,.638,.048,false,.86);
        ribs(.594,.699,[.748,.895],.015,'trunk');
        ribs(.6,.697,[.815],.013,'trunk',clear);
        break;
      case 'amarok':
        lens(.57,.887,.059);
        lens(.721,.936,.074);
        ribs(.744,.858,[.929,.955,1.023,1.049],.015);
        break;
      case 'cls63':
        lens(.664,.624,.025,false,.77,behindCover);
        lens(.741,.656,.031,false,.71,behindCover);
        rear([[.469,.572],[.64,.604],[.759,.626],[.831,.663]],.008,reds);
        break;
      case 'corolla':
        fluted(.351,.606,.589,.127);
        fluted(.619,.671,.589,.122);
        ribs(.402,.591,[.68,.707,.737],.014,'trunk');
        ribs(.610,.69,[.68,.707,.737]);
        break;
      case 'e34':
        lens(.398,.652,.07,true);
        lens(.575,.652,.066);
        ribs(.367,.471,[.754],.04,'trunk',clear);
        ribs(.36,.554,[.68,.702],.014,'trunk');
        ribs(.601,.748,[.68,.702,.75]);
        break;
      case 'g463':
        strip([[.602,.912],[.632,.917],[.662,.912]],.009,ice);
        rear([[.605,.68],[.748,.68],[.759,.692],[.748,.705],[.605,.705]],.012,reds);
        break;
      case 'nexia':
        fluted(.345,.548,.654,.099);
        fluted(.562,.667,.656,.107);
        strip([[.683,.669],[.726,.669]],.032,amber);
        ribs(.535,.754,[.765,.806],.014);
        ribs(.595,.741,[.864],.016,'body',clear);
        break;
      case 'passat': {
        const face=(x,y)=>2.172-(x-.465)*.59-(x-.465)**2*1.15-(y-.624)*1.04;
        panel([[.471,.628,.488,.712],[.520,.628,.521,.722],[.581,.628,.581,.727],
          [.639,.629,.639,.727],[.694,.631,.695,.724],[.729,.633,.725,.715],
          [.747,.633,.742,.692],[.758,.634,.754,.674],[.765,.635,.762,.658]],face,'shell');
        lens(.56,.675,.045,false,1,face);
        lens(.662,.675,.033,false,1,face);
        strip([[.499,.71],[.552,.718],[.692,.717],[.723,.707]],.009,nickel,'body',face);
        ribs(.57,.62,[.733,.755,.777],.012);
        break;
      }
      case 'patrol':
        strip([[.75,1.067],[.887,1.085],[.917,1.03],[.90,.945],[.677,.904]],.015,ice);
        lens(.788,.986,.04,false,.8);
        lens(.858,.993,.04,false,.8);
        ribs(.602,.72,[1.084,1.11],.016,'trunk',reds,.012);
        ribs(.775,.843,[1.049,1.136],.015);
        break;
      case 'rrs':
        lens(.616,.946,.044);
        lens(.735,.95,.052);
        strip([[.565,.981],[.571,.894],[.763,.894],[.811,.953],[.807,.992]],.013,ice);
        ribs(.629,.733,[1.082,1.123],.017,'trunk');
        ribs(.77,.862,[1.082,1.123],.017);
        break;
      case 'tesla':
        lens(.746,.741,.038,false,.86,(x,y)=>depth(x,y)-.041);
        for(let t=0;t<4;t++) {
          const x=.563+.036*t, y=.708+.003*t;
          strip([[x,y],[x+.025,y+.003]],.021,nickel,'body',depth,-.026);
        }
        strip([[.53,.686],[.595,.664],[.684,.668],[.761,.705],[.801,.776]],.013,ice);
        rear([[.453,.948],[.501,.962],[.577,.969]],.014,reds,'trunk');
        rear([[.611,.971],[.689,.978],[.716,.967],[.74,.933],[.743,.892],[.728,.874]],.014,reds);
        break;
      case 'tucson':
        lens(.722,.895,.03,false,.81,behindCover);
        lens(.793,.903,.026,false,.75,behindCover);
        strip([[.535,.889],[.68,.932],[.802,.964]],.011,ice,'body',depth,-.004);
        ribs(.714,.792,[1.137,1.105],.015,'body',reds,.017);
        ribs(.381,.665,[1.103],.014,'trunk',reds,.032);
        break;
      case 'vaz2106':
        lens(.423,.68,.075,true);
        lens(.602,.68,.075,true);
        ribs(.37,.565,[.609,.65,.69],.014);
        ribs(.277,.342,[.653],.034,'body',clear);
        break;
      case 'vaz2107':
        fluted(.381,.605,.713,.148);
        panel([[.616,.634,.616,.779],[.703,.634,.703,.779]],(x,y)=>depth(x,y)+.005,'signal',10);
        ribs(.332,.659,[.711,.732],.013);
        break;
      case 'volga':
        lens(.698,.744,.078,true);
        ribs(.702,.746,[.707,.728,.749],.012);
        break;
      case 'w124': {
        const face=(x,y)=>2.226-(x-.33)*.26-(y-.565)*.34;
        panel([[.345,.574,.405,.73],[.494,.574,.494,.739]],face,'beam',14);
        panel([[.498,.574,.498,.739],[.666,.574,.659,.739]],face,'beam',16);
        const corner=(x,y)=>face(x,y)-6.5*(x-.669)**2;
        panel([[.669,.574,.662,.739],[.798,.579,.754,.729]],corner,'signal',14);
        strip([[.406,.727],[.5,.735],[.659,.735]],.009,nickel,'body',face,.007);
        ribs(.459,.722,[.65,.674,.698],.014);
        ribs(.504,.604,[.731,.757,.783],.014,'trunk');
        ribs(.627,.719,[.731,.757,.783],.014);
        break;
      }
      case 'w212':
        lens(.751,.663,.037,false,.92,behindCover);
        strip([[.495,.58],[.558,.646],[.642,.692]],.009,ice,'body',depth,-.006);
        strip([[.649,.609],[.682,.673],[.709,.705],[.796,.747]],.009,ice,'body',depth,-.006);
        ribs(.482,.547,[.793,.824,.855],.014,'trunk',reds,.006);
        ribs(.599,.789,[.799,.83,.861],.014,'body',reds,.015);
        break;
      case 'w222':
        lens(.698,.693,.04,false,.9,x=>2.24-(x-.69)*.5);
        rear([[.612,.766],[.697,.783],[.733,.804]],.01,reds);
        rear([[.643,.814],[.698,.824],[.739,.843]],.01,reds);
        rear([[.683,.864],[.724,.89],[.751,.901]],.01,reds);
        break;
      case 'x5': {
        lens(.596,.882,.041,false,1,()=>2.264);
        lens(.793,.891,.044,false,.89,()=>2.108);
        ribs(.48,.767,[1.088,1.183],.017,'trunk',reds,.009);
        ribs(.813,.852,[1.097,1.18],.017);
        break;
      }
    }
  }
}
