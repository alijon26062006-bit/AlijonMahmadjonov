"""Картинки деталей одним листом (atlas.png — цвет, atlas_n.png — рельеф). Всё нарисовано кодом по фотографиям салона и кузова; чужих файлов нет."""
import json, math, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__)); S = 2048; PI = math.pi
F = lambda n, b=True: ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf' % ('-Bold' if b else ''), n)
col = Image.new('RGB', (S, S), '#ffffff'); hgt = np.full((S, S), .5, np.float32); K = np.full((S, S), 0, np.float32); TEX = {}; pen = [0, 0, 0]  # полочная укладка
rng = np.random.default_rng(6)
def put(name, im, h=None, k=2.0, pad=4):
    im = im.convert('RGB') if isinstance(im, Image.Image) else Image.fromarray(np.clip(im, 0, 255).astype(np.uint8)).convert('RGB'); w, q = im.size
    if pen[0] + w + 2 * pad > S: pen[0] = 0; pen[1] += pen[2]; pen[2] = 0
    x, y = pen[0] + pad, pen[1] + pad; assert y + q + pad <= S, name; a = np.pad(np.asarray(im), ((pad, pad), (pad, pad), (0, 0)), 'edge'); col.paste(Image.fromarray(a), (x - pad, y - pad))
    if h is not None: hgt[y - pad:y + q + pad, x - pad:x + w + pad] = np.pad(np.asarray(h, np.float32), pad, 'edge'); K[y - pad:y + q + pad, x - pad:x + w + pad] = k
    TEX[name] = ((x + .5) / S, (y + .5) / S, (x + w - .5) / S, (y + q - .5) / S); pen[0] += w + 2 * pad; pen[2] = max(pen[2], q + 2 * pad)
def noise(w, h, r, a=1.0): n = rng.random((h, w)).astype(np.float32); return (np.asarray(Image.fromarray((n * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), np.float32) / 255 - .5) * a
def big(w, h, draw, k=4, bg='#000'): im = Image.new('RGB', (w * k, h * k), bg); draw(ImageDraw.Draw(im), k, im); return im.resize((w, h), Image.LANCZOS)

# обивка сидений: серая клетка с красными строчками (как на фото салона), один лист — вся подушка поперёк
def fabric():
    # вытянутые вверх клетки: светлая шире тёмной, ряды сдвинуты; между швами сплошная красная нить — по крупному плану на фото
    W = 640; y, x = np.mgrid[0:W, 0:W]; row = y // 13; light = (x + 9 * (row % 2)) % 18 < 10; base = np.where(light, 104., 56.) * (.88 + .24 * rng.random((W, W))) + np.where(light, 9 * np.sin(x * 2 * PI / 3.3), 5 * np.sin(y * 2 * PI / 3.3)); r = np.stack([base * 1.0, base, base * .97], -1); h = .5 + .10 * (light - .5) + noise(W, W, .8, .5)
    for i in range(1, 7): d = np.abs(x - int(W * i / 7)); g = np.exp(-(d / 7.0) ** 2); r *= (1 - .45 * g)[..., None]; h -= .5 * g  # швы
    for i in range(7): q = np.abs(x - int(W * (i + .5) / 7)) < 2; r[q & light] = (140, 74, 70); r[q & ~light] = (104, 34, 32)
    put('fabric', r, h, 1.6)
def fabric2():  # кромка сиденья — чёрный кожзам
    grain('vinyl', 256, 256, 52)
def grain(n, w, h, v, r=1.1, k=1.5): g = noise(w, h, r, 3.2) + noise(w, h, 3, 2.0); c = v / 255 * 100 + g * 7; put(n, np.repeat((np.clip(c + 155, 0, 255))[..., None], 3, -1), .5 + g * .28, k)
def dial(name, n, lo, hi, a0, a1, big_step, small, labels, extra=None, red=None, ring=True):
    def d(g, k, im):
        C = n * k / 2; R = C * .985; g.ellipse((C - R, C - R, C + R, C + R), '#0c0d0e'); g.ellipse((C - R, C - R, C + R, C + R), outline='#2a2c2e', width=int(C * .03)); A = lambda v: math.radians(a0 + (a1 - a0) * (v - lo) / (hi - lo)); P = lambda v, r: (C + math.cos(A(v)) * C * r, C - math.sin(A(v)) * C * r)
        if red: g.arc((C * .10, C * .10, C * 1.90, C * 1.90), -math.degrees(A(red[1])) if a1 > a0 else -math.degrees(A(red[0])), -math.degrees(A(red[0])) if a1 > a0 else -math.degrees(A(red[1])), '#c8281e', int(C * .07))
        v = lo
        while v <= hi + 1e-6: b = abs(v / big_step - round(v / big_step)) < 1e-6; g.line((*P(v, .92), *P(v, .78 if b else .85)), '#f2f3f1', int(C * (.028 if b else .016))); v += small
        for t, v in labels: x, y = P(v, .60); g.text((x, y), t, '#f2f3f1', F(int(C * .17)), anchor='mm')
        extra and extra(g, k, C)
    put(name, big(n, n, d))
def gauges():
    W = '#f2f3f1'
    def tach(g, k, C): g.text((C, C * .62), 'x100', W, F(int(C * .11), False), anchor='mm'); g.text((C, C * .75), 'об/мин', W, F(int(C * .10), False), anchor='mm'); [g.ellipse((C * a - C * .075, C * b - C * .075, C * a + C * .075, C * b + C * .075), c) for a, b, c in ((.72, 1.52, '#3a0f0e'), (1.0, 1.60, '#3a0f0e'), (1.28, 1.52, '#3b2c0c'))]
    def spd(g, k, C):
        g.text((C, C * .60), 'км/ч', W, F(int(C * .12), False), anchor='mm'); g.rectangle((C * .74, C * 1.22, C * 1.26, C * 1.38), '#000', '#555', 2)
        for i, t in enumerate('00312'): g.text((C * (.795 + i * .103), C * 1.30), t, W, F(int(C * .12)), anchor='mm')
        for i, t in enumerate('009'): g.rectangle((C * (.80 + i * .12), C * .70, C * (.91 + i * .12), C * .84), '#000', '#444', 1); g.text((C * (.855 + i * .12), C * .77), t, W if i < 2 else '#d43a2a', F(int(C * .11)), anchor='mm')
        for a, c in ((.80, '#0d3014'), (1.0, '#0d2a44'), (1.2, '#0d3014')): g.ellipse((C * a - C * .06, C * 1.58 - C * .06, C * a + C * .06, C * 1.58 + C * .06), c)
    dial('tacho', 320, 0, 80, 225, -45, 10, 2.5, [(str(i), i) for i in range(0, 81, 10)], tach, (62, 80)); dial('speedo', 320, 0, 180, 225, -45, 20, 5, [(str(i), i) for i in range(0, 181, 20)], spd)
    def icon(kind):
        def f(g, k, C):
            w = int(C * .06)
            if kind == 'fuel': g.rectangle((C * .82, C * .42, C * 1.04, C * .78), outline=W, width=w); g.line((C * 1.04, C * .5, C * 1.16, C * .58, C * 1.16, C * .76), W, w); g.text((C * .42, C * 1.36), '0', W, F(int(C * .22)), anchor='mm'); g.text((C * 1.0, C * 1.52), '1/2', W, F(int(C * .17)), anchor='mm'); g.text((C * 1.58, C * 1.36), '1', W, F(int(C * .22)), anchor='mm'); g.ellipse((C * .93, C * 1.68, C * 1.07, C * 1.82), '#4a3208')
            if kind == 'temp': g.line((C, C * .40, C, C * .74), W, w); g.ellipse((C * .92, C * .70, C * 1.08, C * .86), W); [g.line((C * 1.03, C * y, C * 1.16, C * y), W, w // 2) for y in (.46, .56, .66)]; g.text((C * .40, C * 1.38), '50', W, F(int(C * .18)), anchor='mm'); g.text((C * 1.60, C * 1.38), '130', W, F(int(C * .18)), anchor='mm')
            if kind == 'oil': g.polygon([(C * .78, C * .58), (C * 1.10, C * .58), (C * 1.30, C * .46), (C * 1.16, C * .76), (C * .78, C * .76)], outline=W, width=w); g.text((C * .42, C * 1.38), '0', W, F(int(C * .20)), anchor='mm'); g.text((C * 1.0, C * 1.54), '4', W, F(int(C * .18)), anchor='mm'); g.text((C * 1.58, C * 1.38), '8', W, F(int(C * .20)), anchor='mm')
        return f
    for k, r in (('fuel', (0, .12)), ('temp', (.8, 1)), ('oil', (0, .12))): dial('g_' + k, 160, 0, 1, 215, -35, .5, .125, [], icon(k), r)
    dial('clock', 192, 0, 12, 90, -270, 3, 1, [('3', 3), ('6', 6), ('9', 9), ('12', 12)], lambda g, k, C: g.text((C, C * 1.32), 'КВАРЦ', W, F(int(C * .10), False), anchor='mm'))
def emblem():  # ладья на красном щите
    def d(g, k, im): w, h = im.size; g.rectangle((0, 0, w, h), '#d8dcde'); g.rectangle((w * .07, h * .05, w * .93, h * .95), '#a5141b'); q = lambda *p: [(w * a, h * b) for a, b in p]; g.polygon(q((.60, .12), (.38, .30), (.34, .62), (.24, .66), (.26, .78), (.62, .84), (.74, .66), (.72, .58), (.62, .70), (.46, .68), (.50, .40), (.64, .34)), '#e9edee'); g.arc((w * .44, h * .10, w * .80, h * .44), 200, 60, '#e9edee', int(w * .05))
    put('emblem', big(112, 160, d))
def tread():
    n = 256; y, x = np.mgrid[0:n, 0:n] / n; g = np.zeros((n, n)); [np.maximum(g, np.clip(1 - np.abs(x - c) / w, 0, 1) ** .4, out=g) for c, w in ((.22, .022), (.41, .02), (.59, .02), (.78, .022))]
    for i in range(6): t = (y * 6 + .8 * np.abs(x - .5) + (.0 if i % 2 else .0)) % 1; g = np.maximum(g, np.clip(1 - np.abs(t - .5) / .10, 0, 1) ** .5 * ((x < .22) | (x > .78))); t2 = (y * 6 + .5 + 1.6 * (x - .5)) % 1; g = np.maximum(g, np.clip(1 - np.abs(t2 - .5) / .06, 0, 1) ** .5 * (x > .22) * (x < .78) * .9)
    put('tread', np.repeat((255 * (1 - .75 * g))[..., None], 3, -1), 1 - g * .9, 5)
def sidewall():
    def d(g, k, im): w, h = im.size; g.rectangle((0, 0, w, h), '#f4f4f4'); [g.line((0, h * a, w, h * a), '#c8c8c8', k) for a in (.12, .2, .84, .9)]; g.text((w * .25, h * .53), '175/70 R13', '#d5d5d5', F(int(h * .30)), anchor='mm'); g.text((w * .75, h * .53), 'RADIAL  82S', '#d5d5d5', F(int(h * .26)), anchor='mm')
    im = big(512, 72, d); put('sidewall', im, 1 - np.asarray(im.convert('L'), np.float32) / 255, 3)
def quilt():
    w, h = 512, 256; y, x = np.mgrid[0:h, 0:w]; c = np.full((h, w, 3), 0.); base = 92 + noise(w, h, 1.2, 60); dots = ((x % 6 < 2) & (y % 6 < 2)); base = base - 34 * dots; s = np.exp(-((x % 36 - 18) / 2.2) ** 2); base *= 1 - .45 * s; c[...] = base[..., None] * np.array([1, .93, .80]); put('quilt', c, .5 + .3 * np.cos((x % 36 - 18) / 36 * PI) - .2 * dots, 2.5)
def fins():
    w, h = 256, 128; y, x = np.mgrid[0:h, 0:w]; v = 150 + 70 * np.sin(x * 2 * PI / 4) - 60 * (y % 16 < 3); put('fins', np.repeat(v[..., None], 3, -1), .5 + .4 * np.sin(x * 2 * PI / 4), 2)
def mat_ribs():
    w = 256; y, x = np.mgrid[0:w, 0:w]; t = (x % 16) / 16; h = np.clip(1 - np.abs(t - .5) * 3.2, 0, 1) ** .6; put('ribs', np.repeat((150 + 90 * h)[..., None], 3, -1), h, 3)
def ornament():  # тиснение на спице руля
    def d(g, k, im):
        w, h = im.size; g.rectangle((0, 0, w, h), '#fff'); c = '#8d8d8d'
        for s in (-1, 1):
            for i in range(4): x = w / 2 + s * w * (.13 + i * .085); r = h * .20 * (1 - i * .12); g.arc((x - r, h * .5 - r, x + r, h * .5 + r), 40 if s > 0 else -140, 330 if s > 0 else 170, c, 2 * k); g.arc((x - r * .5, h * .42 - r * .5, x + r * .5, h * .42 + r * .5), 0, 300, c, k)
        g.rectangle((w * .455, h * .20, w * .545, h * .80), outline=c, width=2 * k); g.polygon([(w * .505, h * .3), (w * .48, h * .62), (w * .52, h * .68), (w * .525, h * .45)], outline=c, width=k)
    im = big(384, 96, d); put('ornament', im, np.asarray(im.convert('L'), np.float32) / 255, 3)
def lens():
    n = 256
    def d(g, k, im):
        C = n * k / 2
        for i in range(260, 0, -4): t = i / 260; r = C * t; v = int(150 + 95 * (1 - t) ** .6); g.ellipse((C - r, C - r, C + r, C + r), (v, v, int(v * .98)))
        g.ellipse((C * .84, C * .84, C * 1.16, C * 1.16), '#fff8e2')
        for i in range(-9, 10): x = C + i * C * .1; q = math.sqrt(max(0, 1 - (i * .1) ** 2)) * C; g.line((x, C - q, x, C + q), (168, 172, 172) if i % 2 else (238, 240, 238), int(k * 1.2))
        g.line((C * .1, C * .72, C * 1.9, C * .72), '#b8bcbc', 2 * k); g.line((C * .1, C * 1.34, C * 1.9, C * 1.34), '#b8bcbc', 2 * k); g.ellipse((k, k, 2 * C - k, 2 * C - k), outline='#8b9092', width=5 * k)
    im = big(n, n, d); put('lens', im, np.asarray(im.convert('L').filter(ImageFilter.GaussianBlur(1)), np.float32) / 255, 1.5)
def lamp_ribs():
    w = 128; y, x = np.mgrid[0:w, 0:w]; h = np.abs(np.sin(x * PI / 8)) * .6 + np.abs(np.sin(y * PI / 8)) * .4; put('ribbed', np.repeat((170 + 85 * h)[..., None], 3, -1), h, 2.5)
def labels():
    W = '#e9ebea'
    def heater(g, k, im):
        w, h = im.size; g.rectangle((0, 0, w, h), '#101112'); [g.line((w * .08, h * y, w * .74, h * y), '#8b8e90', k) for y in (.26, .50, .74)]; g.polygon([(w * .20, h * .16), (w * .70, h * .16), (w * .70, h * .22)], '#b8261d'); g.polygon([(w * .20, h * .40), (w * .70, h * .40), (w * .70, h * .46)], '#2a62b0'); g.text((w * .86, h * .30), '▲', W, F(int(h * .2)), anchor='mm'); g.text((w * .86, h * .70), '▼', W, F(int(h * .2)), anchor='mm')
    put('heater', big(256, 80, heater))
    def knob(g, k, im): C = im.size[0] / 2; g.ellipse((0, 0, 2 * C, 2 * C), '#161718'); L = lambda *p: g.line([(C * a, C * b) for a, b in p], W, 2 * k); L((.6, .6), (.6, 1.4)); L((1.0, .6), (1.0, 1.4)); L((1.4, 1.0), (1.4, 1.4)); L((.6, 1.0), (1.4, 1.0)); [g.text((C * x, C * y), t, W, F(int(C * .26)), anchor='mm') for x, y, t in ((.6, .42, '1'), (1.0, .42, '3'), (.6, 1.6, '2'), (1.0, 1.6, '4'), (1.42, 1.6, 'R'))]
    put('knob', big(96, 96, knob))
    def hazard(g, k, im): w, h = im.size; g.rectangle((0, 0, w, h), '#a3130f'); g.polygon([(w * .5, h * .2), (w * .82, h * .76), (w * .18, h * .76)], outline='#fff', width=3 * k); g.polygon([(w * .5, h * .42), (w * .65, h * .67), (w * .35, h * .67)], outline='#fff', width=2 * k)
    put('hazard', big(64, 64, hazard))
    def batt(g, k, im): w, h = im.size; g.rectangle((0, 0, w, h), '#e6e6e2'); g.rectangle((0, 0, w, h * .34), '#b3171c'); g.text((w / 2, h * .17), 'АККУМУЛЯТОР', '#fff', F(int(h * .16)), anchor='mm'); g.text((w / 2, h * .52), '12 В   55 А·ч', '#17181a', F(int(h * .17)), anchor='mm'); g.text((w / 2, h * .78), '6СТ-55', '#17181a', F(int(h * .17)), anchor='mm')
    put('battery', big(192, 96, batt))
    def vin(g, k, im): w, h = im.size; g.rectangle((0, 0, w, h), '#b9bcbc'); g.rectangle((2 * k, 2 * k, w - 2 * k, h - 2 * k), outline='#444', width=k); [g.text((w / 2, h * y), t, '#222', F(int(h * .17), False), anchor='mm') for y, t in ((.22, 'ВАЗ-2106'), (.48, 'СДЕЛАНО В СССР'), (.76, 'г. Тольятти'))]
    put('nameplate', big(160, 72, vin))
    def scr(t, fs, bg='#101112', fg='#e8ebec'): return lambda g, k, im: (g.rectangle((0, 0, *im.size), bg), g.text((im.size[0] / 2, im.size[1] / 2), t, fg, F(int(im.size[1] * fs)), anchor='mm'))
    put('b2106', big(192, 56, scr('2106', .8))); put('blada', big(192, 56, scr('LADA', .8)))
    def airf(g, k, im): w, h = im.size; g.rectangle((0, 0, w, h), '#2b6fb0'); g.polygon([(w * .5, h * .12), (w * .88, h * .5), (w * .5, h * .88), (w * .12, h * .5)], '#f0f2f2'); g.text((w / 2, h / 2), 'ЛЕТО\nЗИМА', '#a5141b', F(int(h * .15)), anchor='mm', align='center')
    put('airlabel', big(80, 80, airf))
def build():
    put('white', Image.new('RGB', (24, 24), '#fff')); fabric(); fabric2(); grain('grain', 320, 320, 40, .9, 1.4); gauges(); emblem(); tread(); sidewall(); quilt(); fins(); mat_ribs(); ornament(); lens(); lamp_ribs(); labels(); grain('carpet', 256, 256, 40, .7, 3)
    gy, gx = np.gradient(hgt); n = np.stack([-gx * K * 4, gy * K * 4, np.ones_like(gx)], -1); n /= np.linalg.norm(n, axis=-1, keepdims=True); col.save(os.path.join(HERE, 'atlas.png')); Image.fromarray(((n * .5 + .5) * 255).round().astype(np.uint8)).save(os.path.join(HERE, 'atlas_n.png')); json.dump(TEX, open(os.path.join(HERE, 'atlas.json'), 'w')); print('лист занят на', round((pen[1] + pen[2]) / S * 100), '%'); return TEX
if __name__ == '__main__': build()
