"""Перевод обученных моделей в ONNX и проверка, что ответы не изменились.

python export_models.py <run_dir> <models_dir>
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
import torch.nn as nn

from detector import Exported, TagDetector
from train_hand_reader import SIZE
from train_price_reader import PriceReader


class Prob(nn.Module):
    def __init__(self, net):
        super().__init__()
        self.net = net

    def forward(self, x):
        return self.net(x).softmax(-1)


def export(net, x, path, axes, checks):
    net.eval()
    torch.onnx.export(net, (x,), str(path), input_names=["x"], output_names=["y"], dynamic_axes=axes, opset_version=17, dynamo=False)
    s = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    for c in checks:
        with torch.no_grad():
            a = net(c).numpy()
        b = s.run(None, {"x": c.numpy()})[0]
        assert a.shape == b.shape and np.abs(a - b).max() < 5e-3 * max(1, np.abs(a).max()), (path, np.abs(a - b).max())
    print(path, f"{path.stat().st_size / 1e6:.2f} МБ")


def main():
    run, out = Path(sys.argv[1]), Path(sys.argv[2])
    (out / "client").mkdir(parents=True, exist_ok=True)
    torch.manual_seed(1)
    img = lambda h, w: torch.rand(1, 3, h, w) * 255
    line = lambda w: torch.rand(1, 1, 48, w) * 2 - 1
    load = lambda net, f: (net.load_state_dict(torch.load(f, map_location="cpu")), net.eval())[1]
    # переводятся только те модели, что лежат в папке: остальные остаются прежними
    if (f := run / "detector.pt").exists():
        export(Exported(load(TagDetector(), f)), img(512, 288), out / "client/tag_detector.onnx", {"x": {2: "h", 3: "w"}, "y": {2: "gh", 3: "gw"}}, [img(512, 288), img(384, 512), img(512, 512)])
    for name, size in (("price_reader", {}), ("hand_reader", SIZE)):
        if (f := run / f"{name}.pt").exists():
            export(Prob(load(PriceReader(**size), f)), line(192), out / f"client/{name}.onnx", {"x": {3: "w"}, "y": {1: "t"}}, [line(64), line(192), line(384)])
    # размеры для полосы загрузки и метка версии: после обновления телефон скачает новые модели, а не возьмёт старые из памяти
    files = sorted((out / "client").glob("*.onnx"))
    h = hashlib.sha256(b"".join(hashlib.sha256(f.read_bytes()).digest() for f in files) + (out / "client/chars.json").read_bytes())
    (out / "client/sizes.json").write_text(json.dumps({**{f.name: f.stat().st_size for f in files}, "version": h.hexdigest()[:10]}))


if __name__ == "__main__":
    main()
