// Wheel cross-sections in mm. Rim radius, front lip, outer and inner sidewall positions.
// Reuse the authored wheel faces and their badges wherever they survive the original LOD pass.
const profiles = {
  a4: [231, 113, 117, -117], amarok: [237, 114, 132, -132],
  corolla: [212, 104, 104, -104], e34: [208, 89, 103, -103],
  nexia: [187, 76, 88, -88], passat: [252, 119, 125, -125],
  patrol: [288, 134, 142, -142], rrs: [301, 123, 156, -156],
  tesla: [287, 119, 125, -125], tucson: [276, 119, 124, -124],
  vaz2106: [176, 71, 81, -81], vaz2107: [181, 109, 111, -111],
  volga: [187, 68, 92, -92], x5: [289, 158, 161, -161]
};
const tau = Math.PI * 2;
const blank = () => ({ pos: [], nor: [], rgba: [], rm: [], fx: [], uv: [], ix: [] });
const channels = { pos: 3, nor: 3, rgba: 4, rm: 2, fx: 2, uv: 2 };
const alloy = [.47,.49,.52,.25,.83], chrome = [.65,.68,.72,.16,.94];
const gunmetal = [.07,.08,.095,.32,.73], dark = [.021,.024,.028,.45,.36];
const rubber = [.014,.015,.018,.69,0], side = [.021,.022,.024,.63,0], groove = [.005,.006,.007,.85,0];

// Partition by face, then remap indices without losing any original UV or AO seams.
function select(src, test, mirror = false) {
  const dst = blank(), seen = new Map();
  function use(i) {
    if (seen.has(i)) return seen.get(i);
    const j = seen.size;
    seen.set(i, j);
    for (const [key, width] of Object.entries(channels)) {
      for (let k = 0; k < width; k++) {
        const flip = mirror && !k && (key === 'pos' || key === 'nor');
        dst[key].push(src[key][width*i+k] * (flip ? -1 : 1));
      }
    }
    return j;
  }
  const same = (i,j) => src.pos[3*i]===src.pos[3*j] && src.pos[3*i+1]===src.pos[3*j+1] && src.pos[3*i+2]===src.pos[3*j+2];
  for (let t = 0; t < src.ix.length; t += 3) {
    const a = src.ix[t], b = src.ix[t+1], c = src.ix[t+2];
    if (test(a,b,c) && !same(a,b) && !same(b,c) && !same(c,a)) dst.ix.push(use(a),use(mirror ? c : b),use(mirror ? b : c));
  }
  return dst;
}

function builder(mesh, id) {
  const uv = id === 'nexia' ? [.86,.52] : id === 'cls63' ? [.93,.97] : [.985,.985];
  function vertex(x,y,z,nx,ny,nz,m) {
    const l = Math.hypot(nx,ny,nz);
    mesh.pos.push(x*.001,y*.001,z*.001);
    mesh.nor.push(nx/l,ny/l,nz/l);
    mesh.rgba.push(...m.slice(0,3),1);
    mesh.uv.push(...uv);
    mesh.fx.push(0,0);
    mesh.rm.push(m[3],m[4]);
  }
  // Sweep in the YZ plane around X. Optional per-row materials shade the bead, shoulder and grooves.
  function lathe(profile, mat, count = 48, y0 = 0, z0 = 0) {
    const base = mesh.pos.length/3;
    for (let row = 0; row < profile.length; row++) {
      const [x,r,m] = profile[row], prev = profile[Math.max(0,row-1)], next = profile[Math.min(row+1,profile.length-1)];
      const nx = next[1]-prev[1], nr = prev[0]-next[0];
      for (let i = 0; i < count; ++i) {
        const y = Math.cos(i*tau/count), z = Math.sin(i*tau/count);
        vertex(x,y0+r*y,z0+r*z,nx,nr*y,nr*z,m || mat);
        if (!row) continue;
        const a = base+(row-1)*count+i, b = base+(row-1)*count+(i+1)%count;
        mesh.ix.push(a,a+count,b,b,a+count,b+count);
      }
    }
  }
  // A tapered cast spoke. Flat outer face, turned edges and a deeper barrel-side return.
  function spoke(angle, from, to, mat) {
    const base = mesh.pos.length/3;
    for (const [x,r,w,lean] of [from,to]) {
      const y = Math.cos(angle), z = Math.sin(angle);
      for (const [dx,dw,nx,nt,m] of [[-24,-w,.05,-1,dark],[-4,-w,.5,-.87,gunmetal],[0,3-w,1,-.14,mat],
        [0,w-3,1,.14,mat],[-4,w,.5,.87,gunmetal],[-24,w,.05,1,dark]]) {
        const t = dw+lean;
        vertex(x+dx,r*y-t*z,r*z+t*y,nx,-nt*z,nt*y,m);
      }
    }
    for (let j = base; j < base+5; ++j) mesh.ix.push(j,j+6,j+1,j+1,j+6,j+7);
  }
  function hardware(x, radius, bolts, size = 10) {
    for (let i = 0; i < bolts; i++) {
      const a = i*tau/bolts;
      lathe([[x+4,.5],[x+4,size*.68,alloy],[x+3,size,gunmetal],[x-3,size+2,dark]],gunmetal,6,radius*Math.cos(a),radius*Math.sin(a));
    }
  }
  return { lathe, spoke, hardware };
}

function casing(shape, profile, radius, counts, sport) {
  const [rim, lip, outer, inner] = profile;
  const shoulder = Math.min(30,(radius-rim)*.31);
  const tread = [[lip-9,rim-6,groove],[outer,rim+(radius-rim)*.42,side],
    [outer-1,radius-shoulder],[outer-7,radius-12],[outer-25,radius]];
  for (const t of counts === 2 ? [.36,.64] : [.29,.5,.71]) {
    const x = outer-t*(outer-inner);
    tread.push([x+6,radius],[x,radius-7,groove],[x-6,radius]);
  }
  tread.push([inner+26,radius],[inner,radius-22],[inner+4,rim-4]);
  shape.lathe(tread,rubber);
  shape.lathe([[lip-14,rim-7,gunmetal],[lip+1,rim-5],[lip+3,rim,chrome],[lip-5,rim+6,gunmetal]],sport ? gunmetal : alloy);
}

function rotor(shape,x,r) {
  shape.lathe([[x+2,1,dark],[x+2,r*.46,gunmetal],[x,r*.55],[x,r-4],[x-4,r,dark]],
    [.19,.2,.215,.4,.65],32);
}

// Wheels flattened into a textured disc or broken into shards in the original files.
function newFace(shape,id,profile) {
  const [r,x,,inner] = profile;
  shape.lathe([[inner,r-13],[x-10,r-13],[x,r-5]],gunmetal,36);
  if (id === 'patrol') {
    rotor(shape,x-60,204);
    for (let i=0;i<6;i++) {
      for (const dir of [1,-1]) shape.spoke(i*tau/6,[x-17,80,11,dir*12],[x-3,r-12,21,dir*64],dir>0 ? alloy : gunmetal);
    }
    shape.lathe([[x+4,1],[x+5,36,gunmetal],[x+4,41],[x+5,85],[x-23,87]],alloy,24);
    shape.hardware(x+5,66,6);
    return;
  }
  // Stamped steel. A dished centre and crowned chrome hub on the GAZ, four exposed fasteners on the VAZ.
  const gaz = id === 'volga', daewoo = id === 'nexia', count = gaz ? 10 : daewoo ? 13 : 8;
  const steel = gaz ? [.17,.18,.19,.36,.62] : [.41,.43,.44,.33,.69];
  shape.lathe([[x-48,2],[x-48,r-8]],dark,24);
  shape.lathe([[x+1,1],[x+1,70],[x+7,91],[x+3,110],[x-14,122]],steel,40);
  shape.lathe([[x-19,144],[x-7,151],[x-6,r-5],[x-9,r]],steel,40);
  for (let j = 0; j<count; j++) shape.spoke(j*tau/count,[x+2,101,daewoo ? 14 : 23,0],[x-7,151,daewoo ? 18 : 29,0],steel);
  if (gaz) shape.lathe([[x+30,.5],[x+28,62],[x+22,91],[x+13,100],[x,103]],chrome,40);
  else {
    if (daewoo) shape.lathe([[x+7,.5],[x+8,25],[x+5,30],[x,32]],gunmetal,24);
    else shape.lathe([[x+15,.5],[x+13,27],[x+7,34],[x,34]],chrome,24);
    shape.hardware(x+3,49,4,12);
  }
}

// E34 cross-spoke alloy. The split rim has an inset mesh centre and a turned outer lip.
function basketWeave(shape) {
  shape.lathe([[-87,192,dark],[39,192,dark],[67,176,gunmetal],[79,175],[82,181,chrome],
    [82,190],[88,196,chrome],[88,205]],alloy);
  shape.lathe([[-66,140],[-66,193]],dark,32);
  // Raised bell and machined tracks on the rotor behind the lattice.
  shape.lathe([[9,1,dark],[9,62,gunmetal],[6,75,dark],[6,82],[6,132],[5,136,gunmetal],[6,145],[1,149,dark]],
    [.17,.18,.20,.41,.68],32);
  shape.lathe([[67,.5,dark],[67,26,gunmetal],[71,28,chrome],[71,33],[65,39],[66,72],[68,78],[40,80,gunmetal]],alloy,32);
  shape.hardware(66,60,5);
  const da = tau/24;
  for (let i=0;i<12;i++) {
    const a = i*da*2;
    for (const dir of [-1,1]) {
      const dx = dir>0 ? 0 : -3;
      const cross = [73+dx,115*Math.cos(da),7,dir*115*Math.sin(da)];
      shape.spoke(a,[65+dx,73,9,0],cross,alloy);
      shape.spoke(a,cross,[79+dx,178,8,0],alloy);
      const t = a+dir*da*.5;
      shape.lathe([[85,.5,gunmetal],[81,5,dark]],alloy,6,186*Math.cos(t),186*Math.sin(t));
    }
  }
}

// Keep the Mercedes tread profiles. Add a raised rim protector where the wall turns into the shoulder.
const bands = {
  w124:[108,261], w212:[127,286], g463:[139,344], w222:[142,295], cls63:[122,293]
};
function band(shape,x,r,compact=false) {
  if (compact) return shape.lathe([[x-2,r-5],[x+2,r,side],[x-2,r+5]],rubber,48);
  shape.lathe([[x-2,r-6],[x+2,r-2,side],[x+2,r+2,side],[x-2,r+5]],rubber,64);
}

// Chamfered cap with three polished spokes. The C218 already has its own badge.
function hub(shape,x) {
  shape.lathe([[x,1],[x,29],[x+2,31,chrome],[x+2,34,chrome],[x-6,38]],gunmetal,32);
  for(let i=0;i<3;i++) shape.spoke(i*tau/3,[x+4,1,6,0],[x+3,31,3.5,0],chrome);
}

const floating = {
  tucson: (r,g) => r-g>.12,
  x5: (r,g,b,d,rough) => d>.07 && (b-r>.09 || (rough>.49 && rough<.51 && r<.01)),
  tesla: (r,g) => r-g>.014,
  w212: (r,g) => r-g>.1,
  rrs: (r,g,b,d,rough) => rough>.54 && rough<.56
};

export function wheels(id,s,parts) {
  const src = parts.wheel;
  if (!src) return;
  const profile = profiles[id], n = src.pos.length/3;
  const cut = new Uint8Array(n), staticBrake = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    const x = src.pos[i*3], d = Math.hypot(src.pos[i*3+1],src.pos[i*3+2]);
    const rough = src.rm[i*2], metal = src.rm[i*2+1];
    const r = src.rgba[i*4], g = src.rgba[i*4+1], b = src.rgba[i*4+2];
    staticBrake[i] = !!floating[id]?.(r,g,b,d,rough);
    if (profile) {
      const rubber = id==='vaz2107' ? d>.198 : id==='tesla' ? rough>.98 && d>.233 :
        rough>.45 && metal<.01 && d>.13 && (id==='corolla' || rough>.67);
      cut[i] = rubber || (id==='rrs' && x<-.17);
      if (id==='e34') cut[i] = d>.026 || rough<.48; // Preserve the original blue and white roundel.
    } else if (id==='w124' && rough>.78) {
      // Leftover suspension faces are neither rotational nor centred on the wheel.
      cut[i] = 1;
    }
  }
  if (staticBrake.some(Boolean)) {
    for (const side of ['R','L']) {
      const brake = select(src,(a,b,c)=>staticBrake[a] && staticBrake[b] && staticBrake[c],side==='L');
      if (!brake.ix.length) continue;
      for (let j=0;j<brake.rm.length/2;j++) {
        brake.rm[2*j]=.33; brake.rm[2*j+1]=.42;
        if (id==='tesla') brake.rgba.splice(j*4,3,.36,.012,.009);
      }
      for (const end of ['F','R']) parts['brake'+end+side] = structuredClone(brake);
    }
  }
  const rebuild = ['vaz2106','volga','nexia','patrol'].includes(id);
  const w = parts.wheel = rebuild ? blank() : select(src,(a,b,c)=> !(cut[a] || cut[b] || cut[c] || (staticBrake[a] && staticBrake[b] && staticBrake[c])));
  const shape = builder(w,id);
  if (profile) casing(shape,profile,s.r*1000,s.r>.33 && id!=='amarok' && id!=='patrol' ? 3 : 2,id==='patrol');
  if (bands[id]) band(shape,...bands[id],id==='cls63');
  if (id==='cls63' && parts.wheelRear) band(builder(parts.wheelRear,id),137,293,true);
  if (id==='w124') hub(shape,90);
  if (id==='w212') hub(shape,72);
  if (id==='g463') hub(shape,140);
  // On some imported alloy wheels even the inside of the barrel was as bright as the outer face.
  // Use the direction of the surface to separate the turned edge from the cast-metal recesses.
  if (['a4','amarok','e34','passat','rrs','tesla','w124','tucson','g463','x5','corolla'].includes(id)) {
    for (let i=0;i<w.pos.length/3;i++) {
      if (w.rm[i*2+1]<.69 || w.rgba[4*i]<.29) continue;
      const face = Math.max(0,w.nor[3*i]);
      const k = .22 + .78*face;
      for (let j=0;j<3;j++) w.rgba[i*4+j]*=k;
      w.rm[2*i]=.19+.19*(1-face);
    }
  }
  if (rebuild) newFace(shape,id,profile);
  if (id==='e34') basketWeave(shape);
  if (id === 'passat' || id === 'a4' || id === 'amarok') {
    rotor(shape,id==='a4' ? -8 : 21,id==='amarok' ? 158 : 147);
    const x = id==='a4' ? 121 : id==='amarok' ? 116 : 111;
    shape.lathe([[x+3,.5],[x+3,32],[x+1,38,alloy],[x+1,42],[x-3,44]],gunmetal,24);
    shape.hardware(x-2,55,5);
  }
}
