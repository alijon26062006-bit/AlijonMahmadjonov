"""Достаёт из реальных фото ценников строки с ценой и правильным ответом.

Цена известна из разметки набора Open Prices, место на фото находит OCR.
Строка берётся, только если её цифры в точности совпали с цифрами цены
(так мелкие центы «2⁹⁹», прочитанные OCR как 299, получают верный ответ 2.99).
python harvest_crops.py <parquet...> <папка моделей> <выход.pkl> [пропустить.pkl]
"""
import json
import pickle
import re
import sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from app.vision.ocr import TextDetector, TextReader, crop_quad  # noqa: E402


def init(models):
    global det, rec
    cv2.setNumThreads(1)
    m = models + "/PP-OCRv6_"
    det = TextDetector(m + "tiny_det_onnx/inference.onnx", threads=1)
    rec = TextReader(m + "small_rec_cyrillic_onnx/inference.onnx", m + "small_rec_cyrillic_onnx/inference.yml", threads=1)


def work(row):
    jpg, j = row
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), 1)
    if img is None:
        return []
    want = {}
    for p in j["prices"]:
        if p.get("price") and not p.get("uncertain"):
            s = f"{p['price']:.2f}"
            want[s.replace(".", "")] = s
            if s.endswith(".00"):
                want[s[:-3]] = s[:-3]
    out, quads = [], det(img, 640)
    crops = [crop_quad(img, q) for q in quads]
    for c, (t, s) in zip(crops, rec(crops)):
        d = re.sub(r"\D", "", t)
        letters = len(re.findall(r"[^\W\d_]", t))
        if d in want and len(d) >= 2 and letters <= 1 and s > 0.6 and c.shape[1] < 400:
            out.append((cv2.imencode(".jpg", c, [1, 92])[1].tobytes(), want[d]))
        elif not d and letters >= 3 and s > 0.8 and c.shape[1] < 400 and hash(t) % 6 == 0:
            out.append((cv2.imencode(".jpg", c, [1, 92])[1].tobytes(), "~"))
    return out


if __name__ == "__main__":
    *files, models, dst = sys.argv[1:]
    skip = pickle.load(open(files.pop(), "rb")) if files[-1].endswith(".pkl") else []
    skip = {r[0] for r in skip}
    rows = []
    for f in files:
        for b in pq.ParquetFile(f).iter_batches(100, columns=["image", "output"]):
            for r in b.to_pylist():
                j = json.loads(r["output"])
                if j.get("is_price_tag") and j.get("prices") and r["image"]["bytes"] not in skip:
                    rows.append((r["image"]["bytes"], j))
    with Pool(2, init, (models,)) as p:
        out = [c for r in p.imap_unordered(work, rows, 8) for c in r]
    pickle.dump(out, open(dst, "wb"))
    print(len(rows), "ценников ->", len(out), "строк, из них с ценой", sum(l != "~" for _, l in out))
