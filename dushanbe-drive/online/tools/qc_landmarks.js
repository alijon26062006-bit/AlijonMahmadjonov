// CHROMIUM=/usr/bin/chromium node tools/qc_landmarks.js
// Uses the same import map, textures and Three.js shader hooks as the web client.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '../web');

async function check() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM,
    args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader']
  });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => {
      if (m.type() === 'error') errors.push(m.text());
    });
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      const file = path.resolve(root, '.' + url.pathname);
      if (url.origin !== 'http://localhost' || !file.startsWith(root + path.sep)) return route.abort();
      if (!fs.existsSync(file)) { errors.push('Missing ' + url.pathname); return route.abort(); }
      return route.fulfill({ path: file });
    });
    const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
    const imports = html.match(/<script type="importmap">.*?<\/script>/)[0];
    await page.route('http://localhost/', r => r.fulfill({ contentType: 'text/html', body: imports }));
    await page.goto('http://localhost/');
    const { results, shots } = await page.evaluate(async capture => {
      const T = await import('three');
      const { LANDMARKS, landmarkModel, grove } = await import('./src/landmarks.js');
      const { LITE, loadKit, U } = await import('./src/world.js');
      const { Yards, K } = await import('./src/yards.js');
      const assert = (v, msg) => { if (!v) throw new Error(msg); };
      const results = [], shots = {};
      const renderer = new T.WebGLRenderer({ antialias: true });
      renderer.setSize(844,390);
      const camera = new T.PerspectiveCamera(41,844/390,.06,650);
      const scene = new T.Scene();
      scene.background = new T.Color(0xbcd5ea);
      const ground = new T.Mesh(new T.PlaneGeometry(480,480),new T.MeshStandardMaterial({color:0xd0c6b0}));
      ground.rotation.x=-Math.PI/2;
      scene.add(ground);
      const sun = new T.DirectionalLight(0xffe7ce,2.1);
      scene.add(sun, new T.HemisphereLight(0xe6f7ff,0xe7ceb2,1.6));
      const draw = (id, eye, look) => {
        camera.position.copy(eye);
        camera.lookAt(look);
        sun.position.copy(eye).sub(look).add(new T.Vector3(-11,25,10));
        renderer.render(scene,camera);
        assert(renderer.info.render.triangles>2,id+' empty render');
        assert(!renderer.getContext().getError(),id+' WebGL error');
        if (capture) shots[id] = renderer.domElement.toDataURL();
      };
      assert(new Set(LANDMARKS.map(s => s.id)).size === LANDMARKS.length,'duplicate identifiers');
      for (const { id, lat, lon, url } of LANDMARKS) {
        const g = await landmarkModel(id);
        const bounds = new T.Box3().setFromObject(g), size = bounds.getSize(new T.Vector3());
        assert(lat>36 && lat<42 && lon>67 && lon<76 && size.x*size.y*size.z>0 && isFinite(size.length()),id);
        let tris=0;
        g.traverse(o => {
          if (o.isMesh) tris += (o.geometry.index || o.geometry.attributes.position).count / 3;
        });
        assert(tris>0,id+' has no meshes');
        results.push(id+' '+tris+' triangles, '+size.toArray().map(n=>n.toFixed(1)).join(' × ')+' m');
        if (url.startsWith('data/landmarks/')) {
          const anchor = g.getObjectByName(id), center = bounds.getCenter(new T.Vector3());
          assert(anchor && anchor.userData.longitude===lon && anchor.userData.latitude===lat,id+' coordinates');
          assert(Math.hypot(center.x,center.z)<5 && bounds.min.y<0 && bounds.min.y>-1.5,id+' offset '+bounds.min.toArray());
          scene.add(g);
          const offset = new T.Vector3(.33,.37,1).applyQuaternion(anchor.quaternion).multiplyScalar(size.length()*1.17);
          draw(id,center.clone().add(offset),center);
          scene.remove(g);
        }
      }
      for (const low of [true,false]) {
        LITE.on=low;
        const kit=await loadKit(low ? 0 : 1);
        const p = Array.from({length:20},(_,i)=>[(i%5-2)*7,0,-4-7*Math.floor(i/5),i%5,.88]);
        p.push([2,0,-112,0,1]);
        const trees=grove(kit,p);
        const group=new T.Group();
        group.position.set(-227,0,300);
        trees.position.set(227,0,-300);
        group.add(trees);
        scene.add(group);
        const yards=new Yards({q:low?0:1, scene:group, h:()=>0, up:.02});
        for (const [k,x] of [[K.stop,227],[K.bench,223.3],[K.bin,224.6]]) {
          yards.fill(k,[[x,-300,.04,k,0]]);
          assert(yards.pool[k].count===1,k+' instances');
        }
        const count = () => trees.children[0].count;
        trees.userData.update(227,-300,low);
        const limit=low?4:15;
        assert(count()===p.length-limit,'LOD budget '+count());
        assert(trees.children.slice(1).reduce((n,o)=>n+o.count,0)===2*limit,'near mesh counts');
        U.uWind.value.set(2.5,3);
        U.uTime.value=12;
        draw(low?'street-low':'street',new T.Vector3(-3,1.7,6),new T.Vector3(-1,1.4,0));
        draw(low?'park-low':'park',new T.Vector3(-4,2.3,21),new T.Vector3(0,6,-5));
        trees.userData.update(3,55,low);
        assert(count()===p.length,'distance culling');
        scene.remove(group);
        results.push((low?'lite':'standard')+' near '+limit+', distant '+(p.length-limit)+', park frame '+renderer.info.render.triangles+' triangles');
      }
      renderer.dispose();
      return { results, shots };
    }, !!process.env.SNAP);
    console.log(results.join('\n'));
    for (const [name,data] of Object.entries(shots))
      fs.writeFileSync(path.join(process.env.SNAP,name+'-web.png'),Buffer.from(data.split(',')[1],'base64'));
    if (errors.length) throw new Error(errors.join('\n'));
  } finally {
    await browser.close();
  }
}
check().catch(e=>{ console.error(e); process.exitCode=1; });
