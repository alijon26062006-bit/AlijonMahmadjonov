"""Небо 4096 × 2048 (HDR): рассеяние, облака, настоящие хребты по Copernicus DEM GLO-30. python sky.py <куда.exr> dem1.tif dem2.tif"""
import math, sys
import numpy as np, rasterio
from scipy.ndimage import map_coordinates, gaussian_filter
OUT, DEMS = sys.argv[1], sys.argv[2:]; W, H = 4096, 2048; LON, LAT = 68.7775 + 800 / 87029.15, 38.575 + 40 / 110574.; EYE = 836.
SUN_AZ, SUN_EL = math.radians(128), math.radians(43)  # от севера по часовой: утро, юго-восток
sun = np.array([math.cos(SUN_EL) * math.sin(SUN_AZ), math.sin(SUN_EL), -math.cos(SUN_EL) * math.cos(SUN_AZ)])  # x восток, y вверх, z юг
print("солнце", sun.round(4))
# Godot: направление по u: x = sin((u-.5)·2π)… центр картины — −z (север)
u = (np.arange(W) + .5) / W; el = (.5 - (np.arange(H) + .5) / H) * math.pi; az = (u - .5) * 2 * math.pi  # az от севера, на восток +
ca, sa = np.cos(az)[None], np.sin(az)[None]; ce, se = np.cos(el)[:, None], np.sin(el)[:, None]; dx, dy, dz = ce * sa, np.broadcast_to(se, (H, W)), -ce * ca; mu = dx * sun[0] + dy * sun[1] + dz * sun[2]
# --- рассеяние (Рэлей + Ми, одно рассеяние, упрощённо) ---
y = np.maximum(dy, 0); air = 1 / (y + .05 * np.exp(-9 * y) + .012); br = np.array([5.8, 13.5, 33.1]) * .0068; bm = .011; col = np.zeros((H, W, 3), "f4"); g = .78; sa_ = 1 / (sun[1] + .05)
for c in range(3):
    ext = br[c] * air + bm * air * .9; inn = (br[c] * .75 * (1 + mu ** 2) + bm * 1.1 * (1 - g * g) / (1 + g * g - 2 * g * mu) ** 1.5 * .55); col[..., c] = inn / (br[c] + bm) * (1 - np.exp(-ext)) * math.exp(-(br[c] + bm) * sa_ * .5) * 1.12
col += np.array([.10, .115, .13]) * np.exp(-y * 7)[..., None] * .8  # дымка у горизонта
# --- облака: слой на высоте 1,9 км с объёмом ---
rng = np.random.default_rng(12); G = rng.random((512, 512)).astype("f4")
def ns(x, z): return map_coordinates(G, [z % 512, x % 512], order=1, mode="grid-wrap")
def fbm(x, z, o): return sum(ns(x * 2 ** k + 17 * k, z * 2 ** k + 31 * k) * .55 ** k for k in range(o)) / sum(.55 ** k for k in range(o))
m = dy > .02; t = 1 / (dy[m] + .06); X, Z = dx[m] * t, dz[m] * t; wx, wz = fbm(X * 1.1 + 5, Z * 1.1, 3) * 1.2, fbm(X * 1.1, Z * 1.1 + 9, 3) * 1.2
def dens(px, pz): n = fbm(px * 1.5 + wx, pz * 1.5 + wz, 7); cover = fbm(px * .35 + 3, pz * .35 + 8, 2); return np.clip((n * .72 + cover * .42 - .715) * 5.6, 0, 1)
d0 = dens(X, Z); sx, sz = sun[0] / sun[1], sun[2] / sun[1]; sh = sum(dens(X + sx * s, Z + sz * s) * w for s, w in ((.03, .4), (.08, .35), (.16, .25))); lit = np.exp(-sh * 2.1) * (1 - .35 * d0) ; fw = np.clip(mu[m], 0, 1) ** 8
cl = np.array([1.32, 1.27, 1.2]) * (lit * (1.05 + 1.1 * fw * (1 - d0)))[:, None] + np.array([.34, .41, .52]) * (.55 + .45 * (1 - d0))[:, None]; a = (1 - np.exp(-d0 * 2.6)) * np.clip((dy[m] - .035) / .12, 0, 1); c = col[m]; far = np.clip(1 - dy[m] * 5, 0, .6)[:, None]; cl = cl * (1 - far) + (c * 1.12 + .08) * far; col[m] = c * (1 - a[:, None]) + cl * a[:, None]
# --- горы: луч по карте высот, 70 км ---
r = [rasterio.open(p) for p in DEMS]; D = [q.read(1).astype("f4") for q in r]
def height(lon, lat):
    h = np.zeros(lon.shape, "f4")
    for q, dd in zip(r, D):
        b = q.bounds; k = (lon >= b.left) & (lon < b.right) & (lat > b.bottom) & (lat < b.top); h[k] = map_coordinates(dd, [(b.top - lat[k]) / (b.top - b.bottom) * 3600 - .5, (lon[k] - b.left) / (b.right - b.left) * 3600 - .5], order=1, mode="nearest")
    return h
KX, KZ = math.cos(math.radians(LAT)) * 111320, 110574.; ds = np.concatenate([np.arange(2500, 12000, 45), np.arange(12000, 60000, 110)]); top = np.full(W, -1.); img = np.zeros((H, W, 3), "f4"); hit = np.zeros((H, W), bool); row = lambda e: (.5 - e / math.pi) * H; rows = np.arange(H)[:, None] + .5
s_az = np.sin(az); c_az = np.cos(az); y_prev = np.full(W, H * .5 + 4.)
for q in ds:
    lon, lat = LON + q * s_az / KX, LAT + q * c_az / KZ; h = height(lon, lat); e = np.arctan2(h - EYE - q * q / 12742000 * .87, q); yy = row(e); new = yy < y_prev
    if not new.any(): continue
    E = 60.; hx = (height(lon + E / KX, lat) - height(lon - E / KX, lat)) / (2 * E); hz = (height(lon, lat + E / KZ) - height(lon, lat - E / KZ)) / (2 * E); n = np.stack([-hx, np.ones(W), hz], 1); n /= np.linalg.norm(n, axis=1)[:, None]; dif = np.clip(n @ sun, 0, 1); slope = 1 - n[:, 1]; veg = np.clip((h - 900) / 900, 0, 1)[:, None]; snow = np.clip((h - 2900 + 500 * dif) / 700, 0, 1)[:, None] * np.clip(1.2 - slope * 1.6, 0, 1)[:, None]
    alb = np.array([.30, .26, .17]) * (1 - veg) + np.array([.17, .19, .10]) * veg; alb = alb * (1 - np.clip(slope * 1.8, 0, .7)[:, None]) + np.array([.27, .24, .21]) * np.clip(slope * 1.8, 0, .7)[:, None]; alb = alb * (1 - snow) + .82 * snow; L = alb * (np.array([1.55, 1.45, 1.3]) * dif[:, None] * 1.1 + np.array([.34, .42, .56]) * .8); fog = 1 - math.exp(-q / 21000); sky = np.array([.50, .60, .72]); L = L * (1 - fog) + sky * fog
    k = (rows >= yy) & (rows < y_prev) & new; img = np.where(k[..., None], L[None], img); hit |= k; y_prev = np.where(new, yy, y_prev)
al = gaussian_filter(hit.astype("f4"), .6); col = np.where(hit[..., None], img, col)
gr = dy < 0; col[gr & ~hit] = np.array([.30, .31, .29]); print("горы: пик над горизонтом", round(math.degrees((.5 - y_prev.min() / H) * math.pi), 2), "°")
import bpy
im = bpy.data.images.new("s", W, H, float_buffer=True, alpha=False); im.colorspace_settings.name = "Non-Color"; px = np.ones((H, W, 4), "f4"); px[..., :3] = np.clip(col, 0, 12); im.pixels.foreach_set(px[::-1].ravel()); im.file_format = "OPEN_EXR"; sc = bpy.context.scene; sc.render.image_settings.file_format = "OPEN_EXR"; sc.render.image_settings.color_mode = "RGB"; sc.render.image_settings.color_depth = "16"; sc.render.image_settings.exr_codec = "ZIP"; im.save_render(OUT, scene=sc)
from PIL import Image
t = px[..., :3]; t = t / (1 + t * .55); Image.fromarray((np.clip(t, 0, 1) ** (1 / 2.2) * 255).astype("u1")).resize((1600, 800)).save(OUT.replace(".exr", "_view.png"))
