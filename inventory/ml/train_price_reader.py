"""Обучение модели чтения цены (CNN + BiLSTM + CTC), 48 px в высоту.

python train_price_reader.py <mnist_dir> <шрифты,через,запятую> <реальные.pkl> <out_dir> <минут>
"""
import glob
import math
import pickle
import random
import sys
import time

import cv2
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, IterableDataset

from synth import CHARS, Fonts, load_mnist, sample

cv2.setNumThreads(1)        # иначе процессы загрузки зависают после fork
IDX = {c: i + 1 for i, c in enumerate(CHARS)}
MAXW = 384


def cbr(i, o, k=3, s=1, g=1):
    return nn.Sequential(nn.Conv2d(i, o, k, s, k // 2, groups=g, bias=False), nn.BatchNorm2d(o), nn.ReLU(True))


class Res(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.f = nn.Sequential(cbr(c, c, 3, 1, c), cbr(c, c * 2, 1), nn.Conv2d(c * 2, c, 1, bias=False), nn.BatchNorm2d(c))

    def forward(self, x):
        return x + self.f(x)


class PriceReader(nn.Module):
    def __init__(self, c=(24, 48, 96, 144), hid=96):
        super().__init__()
        self.f = nn.Sequential(
            cbr(1, c[0], 3, 2), Res(c[0]),                       # 24 x W/2
            cbr(c[0], c[1], 3, 2), Res(c[1]), Res(c[1]),         # 12 x W/4
            cbr(c[1], c[2], 3, (2, 1)), Res(c[2]), Res(c[2]),    # 6 x W/4
            cbr(c[2], c[3], 3, (2, 1)), Res(c[3]), Res(c[3]),    # 3 x W/4
            nn.Conv2d(c[3], c[3], (3, 1), bias=False), nn.BatchNorm2d(c[3]), nn.ReLU(True), nn.Dropout(0.1))
        self.rnn = nn.LSTM(c[3], hid, 1, batch_first=True, bidirectional=True)
        self.out = nn.Linear(hid * 2, len(CHARS) + 1)

    def forward(self, x):
        return self.out(self.rnn(self.f(x).squeeze(2).transpose(1, 2))[0])


def to_input(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    if g.shape[1] > MAXW:
        g = cv2.resize(g, (MAXW, 48))
    g = g.astype(np.float32)
    lo, hi = np.percentile(g, 2), np.percentile(g, 98)
    return np.clip((g - lo) / max(hi - lo, 20), 0, 1) * 2 - 1


def jitter(img):
    """Небольшие искажения настоящих строк."""
    h, w = img.shape[:2]
    j = 4
    s = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    d = s + np.random.uniform(-j, j, (4, 2)).astype(np.float32)
    img = cv2.warpPerspective(img, cv2.getPerspectiveTransform(s, d), (w, h), borderMode=cv2.BORDER_REPLICATE)
    img = cv2.resize(img, (max(8, int(w * random.uniform(0.85, 1.2))), 48))
    if random.random() < 0.3:
        img = cv2.GaussianBlur(img, (0, 0), random.uniform(0.5, 1.8))
    return np.clip(img.astype(np.float32) * random.uniform(0.7, 1.2) + np.random.randn(*img.shape) * random.uniform(0, 7), 0, 255).astype(np.uint8)


class Lines(IterableDataset):
    def __init__(self, mnist, fonts, real):
        self.a = (mnist, fonts, real)

    def __iter__(self):
        cv2.setNumThreads(1)
        w = torch.utils.data.get_worker_info()
        random.seed(w.seed); np.random.seed(w.seed % 2 ** 31)
        mn, fo, real = load_mnist(glob.glob(self.a[0] + "/train*")[0]), Fonts(self.a[1]), self.a[2]
        while True:
            pool = []                                       # похожие по ширине строки вместе: меньше пустого поля
            for _ in range(512):
                if real and random.random() < 0.3:
                    b, l = random.choice(real)
                    im = jitter(cv2.imdecode(np.frombuffer(b, np.uint8), 1))
                else:
                    im, l = sample(fo, mn)
                x = to_input(im)
                if x.shape[1] >= 8 * len(l):
                    pool.append((x, l))
            pool.sort(key=lambda v: v[0].shape[1])
            parts = [pool[i:i + 64] for i in range(0, len(pool) - 32, 64)]
            random.shuffle(parts)
            for batch in parts:
                yield self.pack(batch)

    @staticmethod
    def pack(batch):
        W = (max(x.shape[1] for x, _ in batch) + 15) // 16 * 16
        t = np.full((len(batch), 1, 48, W), 0.0, np.float32)
        for i, (x, _) in enumerate(batch):
            t[i, 0, :, :x.shape[1]] = x
        return (torch.from_numpy(t), torch.tensor([x.shape[1] // 4 for x, _ in batch]),
               torch.tensor([IDX[c] for _, l in batch for c in l]), torch.tensor([len(l) for _, l in batch]))


def greedy(logits):
    p = logits.softmax(-1)
    out = []
    for q in p:
        v, i = q.max(1)
        s, prev, conf = "", 0, []
        for a, b in zip(i.tolist(), v.tolist()):
            if a and a != prev:
                s += CHARS[a - 1]; conf.append(b)
            prev = a
        out.append((s, min(conf) if conf else 0.0))
    return out


def test(net, items):
    ok = 0; conf_wrong = 0; conf_n = 0
    with torch.no_grad():
        for im, l in items:
            x = to_input(im)
            x = np.pad(x, ((0, 0), (0, -x.shape[1] % 16)))
            s, c = greedy(net(torch.from_numpy(x)[None, None]))[0]
            a, b = s.strip("~₸₽"), l.strip("~₸₽")
            ok += a == b
            if c > 0.9:
                conf_n += 1; conf_wrong += a != b
    return f"{ok / len(items):.3f} (уверенных {conf_n / len(items):.2f}, из них ошибок {conf_wrong / max(conf_n, 1):.4f})"


def main():
    mnist, fonts, real, out, minutes = sys.argv[1], sys.argv[2].split(","), pickle.load(open(sys.argv[3], "rb")), sys.argv[4], float(sys.argv[5])
    random.seed(7); np.random.seed(7); random.shuffle(real)
    n_val = min(300, len(real) // 6)
    val_real = [(cv2.imdecode(np.frombuffer(b, np.uint8), 1), l) for b, l in real[:n_val]]
    real = [r for r in real[n_val:]]
    prices = [r for r in real if r[1] != "~"]; junk = [r for r in real if r[1] == "~"]
    real = prices + junk[:len(prices) // 4]
    print("реальных строк:", len(real), "контрольных:", n_val, flush=True)
    F, mt = Fonts(fonts), load_mnist(glob.glob(mnist + "/test*")[0])      # контроль на почерке, которого не было в обучении
    val_syn = [sample(F, mt) for _ in range(500)]
    net = PriceReader().to(memory_format=torch.channels_last)
    print("параметров:", sum(p.numel() for p in net.parameters()), flush=True)
    opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-2)
    ctc = nn.CTCLoss(zero_infinity=True)
    dl = iter(DataLoader(Lines(mnist, fonts, real), None, num_workers=2, prefetch_factor=8, multiprocessing_context="spawn"))
    t0 = last = time.time(); step = 0; tot = []
    while (el := (time.time() - t0) / 60) < minutes:
        f = el / minutes
        lr = 2e-3 * min(1, step / 200 + 0.02) * (0.5 + 0.5 * math.cos(math.pi * f)) + 1e-5
        for g in opt.param_groups: g["lr"] = lr
        x, xl, y, yl = next(dl)
        net.train()
        with torch.autocast("cpu", torch.bfloat16):
            o = net(x.to(memory_format=torch.channels_last))
        loss = ctc(o.float().log_softmax(-1).transpose(0, 1), y, xl, yl)
        opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(net.parameters(), 5.0); opt.step()
        step += 1; tot.append(loss.item())
        if time.time() - last > 150:
            net.eval(); last = time.time()
            print(f"{el:.0f} мин, шаг {step}, loss {np.mean(tot[-200:]):.3f} | реальные {test(net, val_real)} | синтетика {test(net, val_syn)}", flush=True)
            torch.save(net.state_dict(), out + "/price_reader.pt")
    net.eval()
    torch.save(net.state_dict(), out + "/price_reader.pt")
    print("ИТОГ | реальные", test(net, val_real), "| синтетика", test(net, val_syn), flush=True)


if __name__ == "__main__":
    main()
