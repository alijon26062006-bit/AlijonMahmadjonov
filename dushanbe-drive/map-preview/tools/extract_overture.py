"""Выгружает слои Overture (данные OSM) по прямоугольнику в GeoJSON.

Запуск: python extract.py <type> [<type> ...]
"""
import json
import sys
import time

import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs
import shapely.wkb

RELEASE = "2026-12-16.0"
BBOX = (68.755, 38.556, 68.800, 38.594)  # запад, юг, восток, север — центр Душанбе
THEME = {
    "building": "buildings", "building_part": "buildings",
    "segment": "transportation",
    "water": "base", "land_use": "base", "land_cover": "base",
    "land": "base", "infrastructure": "base",
    "place": "places",
}
KEEP = ["id", "names", "class", "subtype", "height", "num_floors", "min_height",
        "roof_shape", "roof_color", "facade_color", "facade_material", "roof_material",
        "is_underground", "road_surface", "road_flags", "level", "categories",
        "subclass", "sources"]

s3 = fs.S3FileSystem(anonymous=True, region="us-west-2", proxy_options="http://127.0.0.1:35239")


def extract(kind: str) -> None:
    t = time.time()
    path = f"overturemaps-us-west-2/release/{RELEASE}/theme={THEME[kind]}/type={kind}/"
    dataset = ds.dataset(path, filesystem=s3, format="parquet")
    x0, y0, x1, y1 = BBOX
    flt = ((pc.field("bbox", "xmin") < x1) & (pc.field("bbox", "xmax") > x0)
           & (pc.field("bbox", "ymin") < y1) & (pc.field("bbox", "ymax") > y0))
    cols = [c for c in KEEP if c in dataset.schema.names] + ["geometry"]
    table = dataset.to_table(filter=flt, columns=cols)
    feats = []
    for row in table.to_pylist():
        geom = shapely.wkb.loads(row.pop("geometry"))
        names = row.get("names") or {}
        row["name"] = names.get("primary") if isinstance(names, dict) else None
        row.pop("names", None)
        src = row.pop("sources", None) or []
        row["source"] = ",".join(sorted({s.get("dataset", "") for s in src if s}))
        feats.append({"type": "Feature", "properties": {k: v for k, v in row.items() if v is not None},
                      "geometry": shapely.geometry.mapping(geom)})
    with open(f"ov/{kind}.geojson", "w") as f:
        json.dump({"type": "FeatureCollection", "features": feats}, f, ensure_ascii=False, default=str)
    print(f"{kind}: {len(feats)} объектов за {time.time() - t:.0f} с", flush=True)


if __name__ == "__main__":
    import shapely.geometry  # noqa: F401
    for k in sys.argv[1:]:
        extract(k)
