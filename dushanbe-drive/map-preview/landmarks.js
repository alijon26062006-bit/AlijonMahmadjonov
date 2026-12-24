// Знаменитые здания Душанбе: модели из Blender (tools/landmarks) на своих настоящих местах вместо «коробок» с карты.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

export async function createLandmarks({ base, renderer }) {
  let idx = {}; try { idx = await (await fetch(base + 'index.json')).json(); } catch { /* без моделей останутся дома с карты */ }
  const list = Object.entries(idx).map(([id, v]) => ({ id, ...v })), loader = new GLTFLoader(), cache = new Map(), glow = [];
  const load = id => { if (!cache.has(id)) cache.set(id, loader.loadAsync(base + id + '.glb').then(g => {
    g.scene.updateMatrixWorld(true); const box = new THREE.Box3().setFromObject(g.scene);
    g.scene.traverse(o => { if (!o.isMesh) return; o.castShadow = o.receiveShadow = true; const m = o.material; m.side = THREE.FrontSide; if (/^glass/.test(m.name) && !m.userData.g) { m.userData.g = 1; m.emissive = new THREE.Color('#ffc46a'); m.emissiveIntensity = 0; glow.push([m, 0.55]); } else if (/^light/.test(m.name) && !m.userData.g) { m.userData.g = 1; glow.push([m, 1.4]); } });
    return { scene: g.scene, box }; }).catch(e => { cache.delete(id); throw e; })); return cache.get(id); };
  let night = 0;
  return {
    list,
    // этот контур с карты заменён моделью ('own') или лишний ('drop')
    owns(ring) { let x = 0, z = 0, a = 0; for (let i = 0; i < ring.length; i++) { const p = ring[i], q = ring[(i + 1) % ring.length], c = p[0] * q[1] - q[0] * p[1]; a += c; x += (p[0] + q[0]) * c; z += (p[1] + q[1]) * c; } if (!a) return false; x /= 3 * a; z /= 3 * a;
      for (const l of list) { for (const o of l.own || [[l.x, l.z, 12]]) if (Math.hypot(x - o[0], z - o[1]) < o[2]) return 'own'; for (const o of l.drop || []) if (Math.hypot(x - o[0], z - o[1]) < o[2]) return 'drop'; } return ''; },
    // чего нет на карте: свои непроходимые контуры и поляна без деревьев
    solid(tile, size) { return list.filter(l => l.solid && l.x >= tile.ox && l.x < tile.ox + size && l.z >= tile.oz && l.z < tile.oz + size).flatMap(l => l.solid); },
    clear(x, z) { for (const l of list) if (l.clear && Math.hypot(x - l.x, z - l.z) < l.clear) return true; return false; },
    // модели этого квартала; высота — по самой низкой точке земли под зданием
    build(tile, size, H) { for (const l of list) if (l.x >= tile.ox && l.x < tile.ox + size && l.z >= tile.oz && l.z < tile.oz + size) load(l.id).then(({ scene, box }) => {
      if (!tile.group) return; const o = scene.clone(); let y = -Infinity, lo = Infinity; for (let i = 0; i <= 6; i++) for (let j = 0; j <= 6; j++) { const h = H(l.x + box.min.x + (box.max.x - box.min.x) * i / 6, l.z + box.min.z + (box.max.z - box.min.z) * j / 6); y = Math.max(y, h); lo = Math.min(lo, h); }
      o.position.set(l.x, l.y === 'top' ? y : lo + (y - lo) * 0.7, l.z); o.userData.landmark = l.id; tile.group.add(o); for (const [m, k] of glow) m.emissiveIntensity = night * k; }).catch(() => 0); },
    night(n) { if (Math.abs(n - night) < 0.01) return; night = n; for (const [m, k] of glow) m.emissiveIntensity = n * k; },
  };
}
