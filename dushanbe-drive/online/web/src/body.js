// Тело человека поверх записанных движений: руки тянутся к точке, ноги к педалям, голова смотрит, корпус качает.
import * as T from 'three'; import { clamp, mix } from './world.js';
const A = new T.Vector3(), B = new T.Vector3(), C = new T.Vector3(), D = new T.Vector3(), E = new T.Vector3(), P = new T.Vector3(), q0 = new T.Quaternion(), q1 = new T.Quaternion(), q2 = new T.Quaternion(), m0 = new T.Matrix4(), m1 = new T.Matrix4(), X = new T.Vector3(1, 0, 0), Y = new T.Vector3(0, 1, 0);
export const V = (x, y, z) => new T.Vector3(x, y, z);
// повернуть кость в мировых осях
export function spin(b, q) { b.getWorldQuaternion(q1); b.parent.getWorldQuaternion(q2).invert(); b.quaternion.copy(q2.multiply(q0.copy(q)).multiply(q1)); b.updateMatrixWorld(true); }
export const turn = (b, axis, a) => { if (Math.abs(a) > 1e-4) spin(b, _q.setFromAxisAngle(axis, a)); };
const _q = new T.Quaternion(), _r = new T.Quaternion();
const aim = (b, child, to) => { b.getWorldPosition(A); child.getWorldPosition(B); B.sub(A).normalize(); C.copy(to).sub(A).normalize(); spin(b, _r.setFromUnitVectors(B, C)); };
// две кости до точки; pole — куда смотрит локоть или колено
export function reach(up, mid, end, to, pole, w = 1) { const a = up.getWorldPosition(new T.Vector3()), b = mid.getWorldPosition(new T.Vector3()), c = end.getWorldPosition(new T.Vector3()), l1 = a.distanceTo(b), l2 = b.distanceTo(c); P.copy(to); if (w < 1) P.lerpVectors(c, to, w); const t = P.clone(), d = clamp(t.distanceTo(a), Math.abs(l1 - l2) + .01, (l1 + l2) * .995); D.copy(t).sub(a).normalize(); t.copy(a).addScaledVector(D, d); const x = (l1 * l1 - l2 * l2 + d * d) / (2 * d), h = Math.sqrt(Math.max(0, l1 * l1 - x * x)); if (w < 1) { E.copy(b).sub(a); E.addScaledVector(D, -E.dot(D)).normalize(); E.lerp(pole, w); } else E.copy(pole); E.addScaledVector(D, -E.dot(D)).normalize(); const el = a.clone().addScaledVector(D, x).addScaledVector(E, h); aim(up, mid, el); aim(mid, end, t); }
// ладонь: f — куда смотрят пальцы, th — куда большой палец
export function palm(bone, fin, thumb, f, th, w = 1) { const fr = (a, b, m) => { const z = E.crossVectors(a, b).normalize().clone(), y = new T.Vector3().crossVectors(z, a).normalize(); return m.makeBasis(a, y, z); }; bone.getWorldPosition(A); const cf = fin.getWorldPosition(new T.Vector3()).sub(A).normalize(), ct = thumb.getWorldPosition(new T.Vector3()).sub(A).normalize(); fr(cf, ct, m0); fr(f.clone().normalize(), th.clone().normalize(), m1); _r.setFromRotationMatrix(m1.multiply(m0.transpose())); if (w < 1) _r.slerp(q2.identity(), 1 - w); spin(bone, _r.clone()); }
export function bones(o) { const b = {}; o.traverse(n => { if (n.isBone) b[n.name.replace(/^Bip01[_ ]?/, '')] = n; }); return b; }
export const FIN = [1, 2, 3, 4].flatMap(i => [`Finger${i}`, `Finger${i}1`, `Finger${i}2`]);
