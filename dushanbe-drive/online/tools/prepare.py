"""Файлы для жизни в городе: люди крупным планом, места на карте, шрифты.
    python life.py <godot/game/people> <map-preview/data/pois.json> <node_modules/@fontsource-variable> ../web"""
import sys, json, base64, shutil; from pathlib import Path; from PIL import Image
ppl, pois, fonts, web = map(Path, sys.argv[1:]); out = web / 'data/people'
for f in sorted(ppl.glob('??.glb')):
    shutil.copy(f, out / f.name)
    for part, k in (('body', 1024), ('head', 1024), ('hair', 256)):
        s = ppl / f'{f.stem}_{part}.webp'
        if s.exists(): Image.open(s).convert('RGBA' if part == 'hair' else 'RGB').resize((k, k), Image.LANCZOS).save(web / f'img/{f.stem}_{part}.webp', quality=82, method=6)
L, seen = [], set()
for p in json.loads(pois.read_text()):
    if not (-1950 < p['x'] < 2350 and -3150 < p['z'] < 2350) or p['n'].lower() in seen: continue
    seen.add(p['n'].lower()); L.append([p['n'], p['c'], p['x'], p['z']])
(web / 'data/places.json').write_text(json.dumps(L, ensure_ascii=False, separators=(',', ':')))
R = {'cyrillic-ext': 'U+0460-052F,U+1C80-1C8A,U+20B4,U+2DE0-2DFF,U+A640-A69F,U+FE2E-FE2F', 'cyrillic': 'U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116', 'latin': 'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD'}
css = ['/* Unbounded, (c) The Unbounded Project Authors; Manrope, (c) The Manrope Project Authors. SIL Open Font License 1.1 */']
for fam, w in (('Unbounded', '200 900'), ('Manrope', '200 800')):
    for k, u in R.items(): css.append(f"@font-face{{font-family:'{fam}';font-weight:{w};font-display:swap;src:url(data:font/woff2;base64,{base64.b64encode((fonts / fam.lower() / 'files' / f'{fam.lower()}-{k}-wght-normal.woff2').read_bytes()).decode()}) format('woff2');unicode-range:{u}}}")
(web / 'fonts2.css').write_text('\n'.join(css)); print(len(L), 'мест')
