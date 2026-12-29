"""Общие для всех фигур движения: бой, падение, лежит, подъём, работа ключом, хромота -> web/data/people/acts.json.
Записи: Microsoft Rocketbox (MIT) и база движений Университета Карнеги — Меллона (mocap.cs.cmu.edu, свободное использование), собраны в map-preview/tools/poly/people.py.
    python acts.py <map-preview/data/poly/clips.json> <web/data/people/acts.json>"""
import base64, json, sys
import numpy as np
src, out = sys.argv[1:3]; d = json.load(open(src)); B = d['bones']; keep = [i for i, b in enumerate(B) if 'Finger' not in b]
b64 = lambda a: base64.b64encode(a.tobytes()).decode()
# имя: (движение, с кадра, по кадр, через сколько кадров, повторять)
TAKE = {'limp': ('hurt', 0, None, 1, 1), 'guard': ('guard', 0, None, 3, 1), 'jab': ('jab', 0, None, 1, 0), 'cross': ('cross', 0, None, 1, 0), 'fall': ('fall', 0, None, 2, 0), 'rise': ('rise', 0, None, 5, 0)}
C = {}
for k, (c, a, b, st, loop) in TAKE.items():
    q = d['clips'][c]; n = q['n']; Q = np.frombuffer(base64.b64decode(q['q']), '<i2').reshape(n, len(B), 4)[a:b:st][:, keep]; P = np.frombuffer(base64.b64decode(q['p']), '<f4').reshape(n, 3)[a:b:st]
    if k == 'rise':  # встаёт спиной к началу: разворот и шаг в сторону убраны по ходу движения, в конце человек стоит на своём месте лицом вперёд
        x, y, z, w = (Q[-1, 0] / 32767.); f = np.array([2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)])  # ось y таза смотрит вперёд
        end = np.arctan2(-f[0], -f[2]); end = (end + 2 * np.pi) % (2 * np.pi) - (2 * np.pi if (end + 2 * np.pi) % (2 * np.pi) > np.pi else 0); m = len(Q); u = np.clip((np.arange(m) / (m - 1) - .12) / .8, 0, 1); u = u * u * (3 - 2 * u); an = -end * u; c1, s1 = np.cos(an / 2), np.sin(an / 2); q0 = Q[:, 0] / 32767.; Q = Q.copy(); P = P.copy()
        Q[:, 0] = np.round(np.stack([c1 * q0[:, 0] + s1 * q0[:, 2], c1 * q0[:, 1] + s1 * q0[:, 3], c1 * q0[:, 2] - s1 * q0[:, 0], c1 * q0[:, 3] - s1 * q0[:, 1]], 1) * 32767)
        o = P[-1] * [1, 0, 1]; r = P - u[:, None] * o; P = np.stack([r[:, 0] * np.cos(an) + r[:, 2] * np.sin(an), r[:, 1], -r[:, 0] * np.sin(an) + r[:, 2] * np.cos(an)], 1); print('разворот', round(float(np.degrees(end))))
    C[k] = {'n': len(Q), 'dt': round(q['dt'] * st, 5), 'leg': q['leg'], 'loop': loop, 'q': b64(Q.astype('<i2')), 'p': b64(np.round(P * 10000).astype('<i2'))}
json.dump({'bones': [B[i].replace(' ', '_') for i in keep], 'clips': C}, open(out, 'w'), separators=(',', ':'))
print({k: (c['n'], round(c['n'] * c['dt'], 2)) for k, c in C.items()}, __import__('os').path.getsize(out) // 1024, 'КБ')
