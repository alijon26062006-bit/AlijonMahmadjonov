"""Выгружает слои Overture Maps по прямоугольнику всего Душанбе в parquet (как есть).

    python extract_overture.py <папка> [слой ...]

Без списка слоёв берёт все, что нужны для build_tiles.py.
Прокси (если нужен) берётся из переменной окружения HTTPS_PROXY.
"""
import os, sys, time
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs
import pyarrow.parquet as pq

RELEASE = "2026-12-16.0"
BBOX = (68.69, 38.49, 68.88, 38.65)
THEME = {"building": "buildings", "building_part": "buildings", "segment": "transportation",
         "water": "base", "land_use": "base", "land_cover": "base", "infrastructure": "base", "place": "places"}
DROP = {"bbox", "version", "theme", "type", "filename", "update_time"}

out = sys.argv[1]
kinds = sys.argv[2:] or list(THEME)
os.makedirs(out, exist_ok=True)
proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
s3 = fs.S3FileSystem(anonymous=True, region="us-west-2", **({"proxy_options": proxy} if proxy else {}))
for kind in kinds:
    t = time.time()
    dataset = ds.dataset(f"overturemaps-us-west-2/release/{RELEASE}/theme={THEME[kind]}/type={kind}/", filesystem=s3, format="parquet")
    x0, y0, x1, y1 = BBOX
    flt = ((pc.field("bbox", "xmin") < x1) & (pc.field("bbox", "xmax") > x0) & (pc.field("bbox", "ymin") < y1) & (pc.field("bbox", "ymax") > y0))
    cols = [c for c in dataset.schema.names if c not in DROP]
    table = dataset.to_table(filter=flt, columns=cols)
    pq.write_table(table, os.path.join(out, f"{kind}.parquet"))
    print(f"{kind}: {table.num_rows} за {time.time()-t:.0f} с", flush=True)
