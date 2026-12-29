// Geographic placements for the national view. Source details and the estimated
// coordinates are documented in tools/taj-landmarks.md. Longitude first.
import * as T from 'three';
import { loadGLB, farTree, TREE_H } from './world.js';

const sites = [
  ['nation', 'Дворец нации', 68.778733, 38.576314, 84],
  ['opera', 'Театр оперы и балета имени Айни', 68.794921, 38.568721, 52],
  ['vahdat', 'Кохи Ваҳдат', 68.785576, 38.589790, 61],
  ['museum', 'Национальный музей Таджикистана', 68.779069, 38.581963, 87],
  ['circus', 'Душанбинский цирк', 68.763706, 38.557699, 54],
  ['istiqlol', 'Монумент «Истиқлол»', 68.781660, 38.591170, 62],
  ['parliament', 'Маджлиси Оли', 68.788222, 38.576244, 122],
  ['navruz', 'Кохи Наврӯз', 68.768709, 38.582759, 92],
  ['mosque', 'Центральная соборная мечеть Душанбе', 68.763348, 38.595796, 111],
  ['somoni', 'Памятник Исмоилу Сомони', 68.786114, 38.574072, 19],
  ['rudaki', 'Памятник Рудаки в Душанбе', 68.783597, 38.576616, 13],
  ['library', 'Национальная библиотека', 68.783655, 38.573197, 104],
  ['station', 'Вокзал Душанбе', 68.799650, 38.557055, 67],
  ['ismaili', 'Исмаилитский центр', 68.763492, 38.584890, 52],
  ['borbad', 'Кохи Борбад', 68.762663, 38.582252, 50],
  ['borbad2', 'Малый зал Кохи Борбад', 68.762396, 38.582702, 34],
  ['khqala', 'Худжандская крепость', 69.616217, 40.285742, 51],
  ['khdevor', 'Стена Худжандской крепости', 69.617966, 40.285842, 72],
  ['khbozor', 'Бозори Панҷшанбе', 69.633209, 40.279388, 79],
  ['khmasjid', 'Мечеть шейха Муслихиддина', 69.630585, 40.278873, 51],
  ['hisor', 'Ворота Гиссарской крепости', 68.593764, 38.483598, 18, true],
  ['kokgumbaz', 'Кок-Гумбаз в Истаравшане', 68.996217, 39.908410, 23, true],
  ['hamadoni', 'Мавзолей Мир Саида Али Хамадони в Кулябе', 69.784976, 37.917896, 15, true],
  ['panjrud', 'Мавзолей Рудаки в Панджруде', 68.060545, 39.347039, 9, true]
];

export const LANDMARKS = sites.map(([id, name, lon, lat, radius, local]) =>
  ({ id, name, lon, lat, radius, url: `data/${local ? 'landmarks' : 'marks'}/${id}.glb` }));

// Runtime owns the returned scene. Do not retain large monuments across tile unloads.
export async function landmarkModel(id) {
  const site = LANDMARKS.find(m => m.id === id);
  if (!site) throw new Error('Unknown landmark ' + id);
  const { scene } = await loadGLB(site.url);
  scene.name = site.name;
  scene.traverse(m => {
    if (!m.isMesh) return;
    m.castShadow = m.receiveShadow = true;
    if (/glass|water/i.test(m.material.name)) {
      m.material.transparent = false;
      m.material.roughness = .09;
      m.material.metalness = .2;
    }
  });
  return scene;
}

// Near meshes belong to the shared city kit. The tile owns the lightweight
// crossed planes and a single instance buffer for crowns outside the near zone.
export function grove(kit, points) {
  const group = new T.Group(), pose = new T.Matrix4(), applied = new T.Matrix4(), scale = new T.Vector3();
  const far = farTree();
  const styles = new T.InstancedBufferAttribute(new Float32Array(points.length * 2), 2);
  far.setAttribute('inf', styles);
  const cards = new T.InstancedMesh(far, kit.far, points.length);
  group.add(cards);
  const byType = kit.trees.map((parts, k) => {
    const count = points.filter(p => p[3] === k).length;
    if (!count) return [];
    return parts.map(({ g, mat, m }) => {
      const mesh = new T.InstancedMesh(g, mat, count);
      mesh.userData.keep = true;
      mesh.count = 0;
      mesh.visible = false;
      group.add(mesh);
      return { mesh, m };
    });
  });
  const rows = points.map(([x,y,z,k,s=1]) => ({ x,y,z,k,s,d:Infinity }));
  let lastX = Infinity, lastZ = Infinity, lastLow;
  group.userData.update = (x, z, low) => {
    x -= group.position.x;
    z -= group.position.z;
    if (lastLow === low && Math.abs(lastX-x) < 2 && Math.abs(lastZ-z) < 2) return;
    lastX = x; lastZ = z; lastLow = low;
    let limit = low ? 4 : 15;
    const range = low ? 34 : 67;
    for (const p of rows) p.d = (p.x-x)**2 + (p.z-z)**2;
    rows.sort((a,b) => a.d - b.d);
    cards.count = 0;
    for (const row of byType) for (const { mesh } of row) mesh.count = 0;
    for (const p of rows) {
      pose.makeRotationY((p.x*7 + p.z*3) % (Math.PI*2));
      if (p.k === 5 || (p.d < range*range && limit-- > 0)) {
        pose.scale(scale.setScalar(p.s)).setPosition(p.x, p.y-.05, p.z);
        for (const { mesh, m } of byType[p.k]) {
          mesh.setMatrixAt(mesh.count++, applied.multiplyMatrices(pose,m));
        }
      } else {
        pose.scale(scale.setScalar(TREE_H[p.k]*1.06*p.s)).setPosition(p.x,p.y,p.z);
        styles.setXY(cards.count,p.k,-1); // This tile, not the city shader, chooses the LOD.
        cards.setMatrixAt(cards.count++,pose);
      }
    }
    styles.needsUpdate = true;
    for (const mesh of group.children) {
      mesh.visible = !!mesh.count;
      if (mesh.visible) {
        mesh.instanceMatrix.needsUpdate = true;
        mesh.computeBoundingSphere();
      }
    }
  };
  group.userData.update(1e8,1e8,true);
  return group;
}
