"""Собирает два открытых набора в один сжатый: python prepare_detection.py <папка с data> <выход.pkl>"""
import glob
import pickle
import sys
from multiprocessing import Pool

import cv2
import numpy as np
import pyarrow.parquet as pq

SIDE = 720


def load(path):
    out = []
    cv2.setNumThreads(1)
    src = "off" if "/off/" in path else "shat"
    split = "val" if "val" in path.rsplit("/data/", 1)[1] else "train"
    for batch in pq.ParquetFile(path).iter_batches(batch_size=16, columns=["image", "objects"]):
        for row in batch.to_pylist():
            img = cv2.imdecode(np.frombuffer(row["image"]["bytes"], np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                continue
            h, w = img.shape[:2]
            b = np.array(row["objects"]["bbox"], np.float32).reshape(-1, 4)
            if src == "off":
                b = b[:, [1, 0, 3, 2]]
            else:
                b = np.concatenate([b[:, :2] - b[:, 2:] / 2, b[:, :2] + b[:, 2:] / 2], 1)
            s = min(1.0, SIDE / max(h, w))
            img = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
            h, w = img.shape[:2]
            out.append((src, split, cv2.imencode(".jpg", img, [1, 90])[1].tobytes(), b * [w, h, w, h]))
    return out


if __name__ == "__main__":
    files = glob.glob(sys.argv[1] + "/off/data/*.parquet") + glob.glob(sys.argv[1] + "/shat/data/*/*.parquet")
    with Pool(4) as p:
        rows = [r for part in p.imap_unordered(load, files) for r in part]
    pickle.dump(rows, open(sys.argv[2], "wb"))
    for s in ("off", "shat"):
        for t in ("train", "val"):
            sel = [r for r in rows if r[0] == s and r[1] == t]
            print(s, t, len(sel), "ценников:", sum(len(r[3]) for r in sel))
