"""Обучение модели цен от руки (CNN + BiLSTM + CTC) на отбеленных строках.

python train_hand_reader.py <папка EMNIST digits> <шрифты,через,запятую> <out_dir> <минут>
"""
import gzip
import math
import random
import sys
import time

import cv2
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, IterableDataset

from hand import sample
from synth import Fonts
from train_price_reader import Lines, PriceReader, greedy, to_input

SIZE = dict(c=(20, 40, 72, 112), hid=80)
WORDS = "Хлеб Молоко Сахар Рис Чай Мука Соль Масло Алма Нан Сүт Шай Сок Мясо скидка новый цена кг шт".split()


def emnist(folder, split):
    """EMNIST хранит картинки повёрнутыми."""
    x = np.frombuffer(gzip.open(f"{folder}/{split}-images-idx3.gz").read(), np.uint8, offset=16).reshape(-1, 28, 28).transpose(0, 2, 1)
    y = np.frombuffer(gzip.open(f"{folder}/{split}-labels-idx1.gz").read(), np.uint8, offset=8)
    return [x[y == d] for d in range(10)]


class Hand(IterableDataset):
    def __init__(self, folder, fonts):
        self.a = (folder, fonts)

    def __iter__(self):
        cv2.setNumThreads(1)
        w = torch.utils.data.get_worker_info()
        random.seed(w.seed); np.random.seed(w.seed % 2 ** 31)
        d, F = [emnist(self.a[0], "train")], Fonts(self.a[1])
        while True:
            pool = []
            while len(pool) < 512:
                im, l = sample(F, d, WORDS); x = to_input(im)
                if x.shape[1] >= 8 * len(l): pool.append((x, l))
            pool.sort(key=lambda v: v[0].shape[1])
            parts = [pool[i:i + 64] for i in range(0, 512, 64)]
            random.shuffle(parts)
            for p in parts: yield Lines.pack(p)


def test(net, items):
    ok = conf = bad = 0
    with torch.no_grad():
        for im, l in items:
            x = to_input(im); x = np.pad(x, ((0, 0), (0, -x.shape[1] % 16)))
            s, c = greedy(net(torch.from_numpy(x)[None, None]))[0]
            good = s.strip("~₸") == l.strip("~₸"); ok += good
            if c > 0.85: conf += 1; bad += not good
    return f"верно {ok / len(items):.3f}, уверенных {conf / len(items):.2f}, из них ошибок {bad / max(conf, 1):.4f}"


def main():
    folder, fonts, out, minutes = sys.argv[1], sys.argv[2].split(","), sys.argv[3], float(sys.argv[4])
    torch.set_num_threads(2)
    random.seed(5); np.random.seed(5); torch.manual_seed(5)
    F, mt = Fonts(fonts), [emnist(folder, "test")]
    val = [sample(F, mt, WORDS) for _ in range(600)]
    net = PriceReader(**SIZE).to(memory_format=torch.channels_last)
    opt, ctc = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-2), nn.CTCLoss(zero_infinity=True)
    dl = iter(DataLoader(Hand(folder, fonts), None, num_workers=2, prefetch_factor=8, multiprocessing_context="spawn"))
    next(dl); t0 = last = time.time(); step = 0; tot = []
    while (el := (time.time() - t0) / 60) < minutes:
        for g in opt.param_groups: g["lr"] = 2e-3 * min(1, step / 200 + 0.02) * (0.5 + 0.5 * math.cos(math.pi * el / minutes)) + 1e-5
        x, xl, y, yl = next(dl); net.train()
        with torch.autocast("cpu", torch.bfloat16): o = net(x.to(memory_format=torch.channels_last))
        loss = ctc(o.float().log_softmax(-1).transpose(0, 1), y, xl, yl)
        opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(net.parameters(), 5.0); opt.step(); step += 1; tot.append(loss.item())
        if time.time() - last > 120:
            net.eval(); last = time.time(); torch.save(net.state_dict(), out + "/hand_reader.pt")
            print(f"{el:.0f} мин, шаг {step}, loss {np.mean(tot[-200:]):.3f} | {test(net, val)}", flush=True)
    net.eval(); torch.save(net.state_dict(), out + "/hand_reader.pt"); print("ИТОГ |", test(net, val), flush=True)


if __name__ == "__main__":
    main()
