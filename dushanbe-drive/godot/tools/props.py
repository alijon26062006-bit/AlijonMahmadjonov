"""Мебель улицы (фонарь, скамейка, урна, светофор, остановка) и вывески. python props.py <куда>"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from build import Batch
from glb import Glb
OUT = Path(sys.argv[1]); X, Z = np.array([1., 0, 0]), np.array([0, 0, 1.]); G = Glb(); DK, IR = (.12, .13, .14), (.2, .21, .22)
def item(name):
    def go(f): b = Batch(1e6); f(b); G.node(name, mesh=G.mesh(name, [G.prim(m, *(lambda v: (v[0], v[4], v[1], v[2]))([np.concatenate(q) for q in q5[:5]]), color=np.concatenate(q5[3])) for (m, _, _), q5 in sorted({(k[0], 0, 0): v for k, v in merge(b).items()}.items())])); print(name, b.tris())
    return go
def merge(b):
    o = {}
    for (m, i, j), v in b.d.items():
        q = o.setdefault((m, 0, 0), [[], [], [], [], [], 0]); [q[k].extend(v[k]) for k in range(4)]; q[4].extend(x + q[5] for x in v[4]); q[5] += v[5]
    return o
@item("lamp")
def _(b):  # чугунный фонарь проспекта: +z — к дороге
    b.lathe("iron", (0, 0, 0), [(.26, 0), (.26, .12), (.2, .16), (.18, .5), (.21, .55), (.13, .7), (.1, 1.1), (.115, 1.16), (.075, 1.25), (.062, 6.6), (.09, 6.7), (.05, 6.85), (.03, 7.3), (.055, 7.36), (.0, 7.46)], 14, DK)
    for s, l in ((1, 1.7), (-1, .9)):
        pts = [(0, 6.3, 0)] + [(0, 6.3 + .75 * np.sin(t * 1.57), s * l * t) for t in np.linspace(.2, 1, 6)]; [b.tube("iron", p, q, .03, .027, 8, DK, False) for p, q in zip(pts[:-1], pts[1:])]
        o = np.array(pts[-1]); b.lathe("iron", o + (0, -.12, 0), [(.0, .16), (.05, .14), (.2, .06), (.24, 0), (.2, -.02)][::-1], 14, DK); b.lathe("lampglass", o + (0, -.36, 0), [(.0, 0), (.1, .02), (.17, .1), (.19, .2), (.17, .24)], 14, (1, .97, .9))
@item("bench")
def _(b):  # +z — вперёд
    for s in (-.75, .75): [b.box("iron", (s, 0, z), X, Z, .06, h, .06, DK) for z, h in ((.2, .42), (-.2, .84))]; b.box("iron", (s, .4, 0), X, Z, .06, .05, .5, DK); b.box("iron", (s, .62, .02), X, Z, .06, .04, .44, DK); b.box("iron", (s, .42, .22), X, Z, .05, .2, .05, DK)
    for i in range(5): b.box("wood", (0, .45, -.18 + i * .1), X, Z, 1.8, .035, .085, (1, 1, 1), 1)
    for i in range(4): b.box("wood", (0, .54 + i * .1, -.235 - i * .02), X, Z, 1.8, .08, .03, (1, 1, 1), 1)
@item("bin")
def _(b): b.lathe("iron", (0, 0, 0), [(.0, .02), (.2, .02), (.23, .1), (.25, .7), (.27, .74), (.23, .76), (.21, .6), (.0, .58)], 14, IR)
@item("signal")
def _(b):  # +z — навстречу водителю
    b.tube("iron", (0, 0, 0), (0, 3.7, 0), .06, .055, 10, IR); b.tube("iron", (0, 0, 0), (0, .3, 0), .11, .1, 10, IR); b.box("black", (0, 2.55, .13), X, Z, .34, 1.02, .2, DK); b.box("black", (.3, 2.2, 0), X, Z, .2, .5, .16, DK)
    for i, (m, y) in enumerate((("sig_g", 2.72), ("sig_y", 3.05), ("sig_r", 3.38))): b.tube("black", (0, y, .23), (0, y, .25), .14, .14, 14, DK); t = np.linspace(0, 6.283, 17); b.put(m, np.r_[[(0, y, .255)], np.c_[np.cos(t) * .115, y + np.sin(t) * .115, t * 0 + .255]], (0, 0, 1), np.r_[[(.5, .5)], np.c_[np.cos(t), np.sin(t)] * .5 + .5], (1, 1, 1), [q for k in range(16) for q in (0, k + 1, k + 2)]); b.tube("black", (0, y + .15, .23), (0, y + .15, .42), .02, .02, 6, DK)
@item("stop")
def _(b):  # остановка: +z — к дороге
    for x in (-1.9, 1.9): [b.box("iron", (x, 0, z), X, Z, .08, 2.5, .08, IR) for z in (-.7, .55)]
    b.box("metal", (0, 2.5, 0), X, Z, 4.3, .12, 1.8, (.75, .77, .78)); b.quad("pane", (-1.86, .25, -.7), (1.86, .25, -.7), (1.86, 2.4, -.7), (-1.86, 2.4, -.7), (.5, .55, .56)); [b.box("wood", (0, .45, -.45 + i * .11), X, Z, 2.8, .04, .09) for i in range(3)]; [b.box("iron", (x, 0, -.35), X, Z, .06, .45, .3, IR) for x in (-1.2, 1.2)]
G.save(OUT / "props.glb")
# вывески: обычные таджикские слова, без названий настоящих фирм
F = sys.argv[2]; W = [("ҚАҲВАХОНА", "#5a2f1d", "#fff"), ("НОНВОЙХОНА", "#f2e6cf", "#8a3b12"), ("ДОРУХОНА", "#0f7a4a", "#fff"), ("МАҒОЗА", "#1d2f55", "#ffd34d"), ("КИТОБ", "#f3f1ea", "#1b1f2a"), ("САРТАРОШХОНА", "#20242c", "#f1c9a0"), ("ОШХОНА", "#8c1f1f", "#fff2d8"), ("ГУЛҲО", "#f4f0f2", "#b3265c"), ("БОНК", "#0e3b5e", "#fff"), ("ПОЙАФЗОЛ", "#e8e4da", "#2a2a2a"), ("СОАТҲО", "#111418", "#d9b26a"), ("ЛИБОС", "#f7f6f2", "#0f0f0f"), ("ЗАРГАРӢ", "#20160c", "#e8c069"), ("ШИРИНИҲО", "#f7d9dd", "#7a2036"), ("ТЕЛЕФОН", "#1450a3", "#fff"), ("МЕВА", "#2f6b2a", "#fff6cf")]
im = Image.new("RGB", (2048, 2048)); d = ImageDraw.Draw(im)
for n, (t, bg, fg) in enumerate(W):
    x, y = n % 2 * 1024, n // 2 * 256; d.rectangle([x, y, x + 1023, y + 255], fill=bg); s = 150; f = ImageFont.truetype(F, s)
    while d.textlength(t, font=f) > 880: s -= 4; f = ImageFont.truetype(F, s)
    d.text((x + 512, y + 124), t, font=f, fill=fg, anchor="mm")
im.save(OUT.parent / "tex/signs.webp", quality=90)
