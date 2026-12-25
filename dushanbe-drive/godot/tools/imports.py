"""Настройки ввоза картинок для Godot (файлы .import): сжатие в видеопамяти, уменьшенные копии, нормали. python imports.py <папка игры>"""
import sys
from pathlib import Path
R = Path(sys.argv[1])
for f in [*R.rglob("*.webp"), *R.rglob("*.png"), *R.rglob("*.exr")]:
    i = f.with_name(f.name + ".import"); n = f.stem
    if "ui" in f.parts or ".godot" in f.parts: continue
    nm = n.endswith("_n"); raw = n in ("ao", "far_mask"); hq = any(k in n for k in ("head", "body", "atlas")) and not nm; sky = f.suffix == ".exr"
    mode, high, nr = 0 if raw else 2, "true" if hq or sky else "false", 1 if nm else 2
    if i.exists() and all(q in i.read_text() for q in (f"compress/mode={mode}\n", f"high_quality={high}\n", f"normal_map={nr}\n")): continue  # уже настроено
    i.write_text(f'''[remap]

importer="texture"
type="CompressedTexture2D"

[deps]

source_file="res://{f.relative_to(R)}"

[params]

compress/mode={mode}
compress/high_quality={high}
compress/hdr_compression=1
compress/normal_map={nr}
compress/channel_pack=0
mipmaps/generate=true
mipmaps/limit=-1
roughness/mode=0
process/fix_alpha_border=true
process/hdr_as_srgb=false
process/size_limit=0
detect_3d/compress_to=0
''')
for f in R.glob("sound/*.wav"):
    i = f.with_name(f.name + ".import"); loop = 2 if f.stem in ("engine", "horn", "skid", "city") else 1
    if not i.exists() or f"edit/loop_mode={loop}\n" not in i.read_text(): i.write_text(f'''[remap]

importer="wav"
type="AudioStreamWAV"

[deps]

source_file="res://{f.relative_to(R)}"

[params]

force/8_bit=false
force/mono=false
force/max_rate=false
force/max_rate_hz=44100
edit/trim=false
edit/normalize=false
edit/loop_mode={loop}
edit/loop_begin=0
edit/loop_end=-1
compress/mode=0
''')
