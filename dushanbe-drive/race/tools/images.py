"""Покрытия (слои земли), вывески, деревья-картинки, лица кнопок. python images.py ../../godot/game ../../map-preview/data/poly ../web/img"""
import sys, random, math; from pathlib import Path; from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance; import numpy as np
G, M, O = map(Path, sys.argv[1:4]); T = G / "tex"
def tex(p, name, k=1024, bright=1., sat=1., con=1.): i = Image.open(p).convert("RGB").resize((k, k), Image.LANCZOS); i = ImageEnhance.Color(ImageEnhance.Contrast(ImageEnhance.Brightness(i).enhance(bright)).enhance(con)).enhance(sat); i.save(O / name, quality=80, method=6)
# 0 асфальт, 1 плитка, 2 газон, 3 двор, 4 гранит, 5 камень стен, 6 земля обочины, 7 скала
def rock():
    r = np.random.default_rng(5); n = 1024; f = np.fft.rfftfreq(n)[None, :], np.fft.fftfreq(n)[:, None]; k = np.hypot(f[0], f[1] * 2.2); k[0, 0] = 1
    def noise(p): w = np.fft.irfft2(np.fft.rfft2(r.standard_normal((n, n))) / k ** p); return (w - w.mean()) / w.std()
    a, b, c = noise(1.55), noise(1.2), noise(1.9); h = np.abs(a) * 1.1 + .35 * np.abs(b); gx, gy = np.gradient(h, axis=1), np.gradient(h, axis=0); sh = np.clip(.62 - gx * 2.6 - gy * 3.4, .18, 1.1)
    col = np.array([.50, .46, .41]) * (1 + .13 * c[..., None] * np.array([1, .9, .7])) * sh[..., None]; Image.fromarray((np.clip(col * 1.15, 0, 1) * 255).astype(np.uint8)).save(O / "g7.webp", quality=80, method=6)
tex(T / "asphalt.webp", "g0.webp", bright=.78, sat=.5); tex(T / "paving.webp", "g1.webp"); tex(T / "lawn.webp", "g2.webp", bright=.95, sat=.85); tex(T / "concrete.webp", "g3.webp", bright=.86, sat=.8); tex(T / "granite.webp", "g4.webp", bright=1.0); tex(T / "stone.webp", "g5.webp", bright=.95); tex(M / "dirt.webp", "g6.webp"); rock()
for t in ("ash", "chinar", "chinar2", "pine", "poplar"): Image.open(G / f"nature/far_{t}.webp").save(O / f"far_{t}.webp", quality=80, method=6)
Image.open(G / "nature/leaves.webp").resize((1024, 1024), Image.LANCZOS).save(O / "leaves.webp", quality=80, method=6); Image.open(G / "nature/pine.webp").resize((512, 512), Image.LANCZOS).save(O / "pine.webp", quality=80, method=6)
for b in ("ash", "chinar", "pine", "poplar"): Image.open(G / f"nature/bark_{b}.webp").convert("RGB").resize((256, 256), Image.LANCZOS).save(O / f"bark_{b}.webp", quality=78, method=6)
for f in ("vaz2106_atlas.webp",): Image.open(G / "cars" / f).save(O / f, quality=84, method=6)
# вывески: 4 x 16, типовые слова, не настоящие заведения
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"; F2 = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
S = [("ДОРУХОНА", "#0b7a3b", "#eafff0", 0), ("ЧОЙХОНА", "#5a1f12", "#ffd88a", 1), ("НОНИ ГАРМ", "#f0b429", "#4a1d05", 0), ("САРТАРОШХОНА", "#10131a", "#ff5a7a", 0), ("КАФЕ «ШАБНАМ»", "#141414", "#ffcf6b", 1), ("ОШИ ПАЛОВ", "#8f1717", "#fff0c8", 1), ("МАҒОЗАИ 24", "#0c4da2", "#ffffff", 0), ("ГУЛҲО", "#f7f3ee", "#c2185b", 1), ("КИТОБ", "#22384f", "#f6e7c1", 1), ("ТЕЛЕФОН ВА ТАЪМИР", "#ffd200", "#111111", 0), ("ЛИБОС", "#111111", "#f2f2f2", 1), ("ПОЙАФЗОЛ", "#f1f1f1", "#1a1a1a", 0), ("БОНК", "#073b2f", "#d6ff70", 0), ("САМБӮСА", "#d9480f", "#fff4e0", 0), ("ШИРИНИҲО", "#ffe3ec", "#b3124b", 1), ("ҚАННОДӢ", "#3a1d0f", "#ffd9a0", 1), ("ДАНДОНПИЗИШК", "#e9fbff", "#04708a", 0), ("АТЛАС ВА АДРАС", "#4b0f56", "#ffd45c", 1), ("ЗАРГАРӢ", "#0d0d0f", "#e8c46a", 1), ("ВАРЗИШ", "#e4002b", "#ffffff", 0), ("МОБИЛИ ХОНА", "#36404a", "#ffffff", 0), ("ОШХОНА", "#0f3d3e", "#ffe08a", 0), ("ҚАҲВА", "#2a1a12", "#ffffff", 1), ("НОТАРИУС", "#ffffff", "#123a73", 1), ("АВТОҚИСМҲО", "#1b1b1b", "#ff8a00", 0), ("ШАШЛЫК", "#1c0d08", "#ff6a2b", 0), ("ПРОДУКТЫ", "#d8f3dc", "#14532d", 0), ("АПТЕКА", "#ffffff", "#0b8f46", 0), ("ЦВЕТЫ", "#20122b", "#ff8fd0", 1), ("ПЕКАРНЯ", "#fff1d6", "#7a3b00", 1), ("ФОТО", "#101820", "#38e1ff", 0), ("ОПТИКА", "#eef3ff", "#1b3fae", 0)]
w, h = 512, 64; im = Image.new("RGB", (2 * w, 16 * h)); D = ImageDraw.Draw(im)
for i, (t, bg, fg, f) in enumerate(S):
    x, y = i % 2 * w, i // 2 * h; D.rectangle([x, y, x + w - 1, y + h - 1], fill=bg); s = 40
    while True:
        ft = ImageFont.truetype(F2 if f else F, s); b = D.textbbox((0, 0), t, font=ft)
        if b[2] - b[0] < w - 60: break
        s -= 2
    D.rectangle([x + 3, y + 3, x + w - 4, y + h - 4], outline=fg, width=2); D.text((x + w / 2, y + h / 2), t, font=ft, fill=fg, anchor="mm")
im.save(O / "signs.webp", quality=88, method=6)
# 8 сухая трава пустырей: земля и стебли, рисунок свой, края сходятся
def drygrass(n=1024):
    r = np.random.default_rng(8); f = np.hypot(np.fft.rfftfreq(n)[None, :], np.fft.fftfreq(n)[:, None]); f[0, 0] = 1
    def noise(p): w = np.fft.irfft2(np.fft.rfft2(r.standard_normal((n, n))) / f ** p); return (w - w.mean()) / w.std()
    a, b = noise(1.4), noise(.5); im = Image.fromarray((np.clip(np.array([.47, .39, .28]) * (1 + .10 * a + .10 * b)[..., None], 0, 1) * 255).astype(np.uint8)); D = ImageDraw.Draw(im); rd = random.Random(8); d = noise(1.7)
    for k in range(52000):
        x, y = rd.randrange(n), rd.randrange(n)
        if d[y, x] + rd.gauss(0, .7) < -.55: continue
        t = k / 52000; an = rd.gauss(-math.pi / 2, .75); L = rd.uniform(9, 30); g = rd.random(); c = (rd.uniform(.60, .80), rd.uniform(.52, .66), rd.uniform(.30, .40)) if g < .62 else (rd.uniform(.40, .52), rd.uniform(.44, .54), rd.uniform(.20, .27)) if g < .9 else (.30, .24, .16); c = tuple(int(255 * v * (.62 + .42 * t)) for v in c); u, v = math.cos(an) * L, math.sin(an) * L
        for ox in ((0, n, -n) if x < 32 or x > n - 32 else (0,)):
            for oy in ((0, n, -n) if y < 32 or y > n - 32 else (0,)): D.line([(x + ox, y + oy), (x + ox + u * .55, y + oy + v * .55), (x + ox + u + rd.uniform(-3, 3), y + oy + v)], fill=c, width=1 if t < .7 else 2)
    im.save(O / "g8.webp", quality=66, method=6)
if __name__ == "__main__": drygrass()
