"""Обучение детектора ценников на CPU.

python train_detector.py detection.pkl model.safetensors out_dir [эпох]
"""
import math
import pickle
import random
import sys
import time

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

from detector import Exported, TagDetector

S = 416


def augment(img, boxes):
    h, w = img.shape[:2]
    long = max(h, w)
    scale = S / long * math.exp(random.uniform(math.log(0.8), math.log(2.4)))
    ang = math.radians(random.gauss(0, 6))
    ax = math.exp(random.gauss(0, 0.08))
    if len(boxes) and random.random() < 0.7:  # центр окна рядом со случайным ценником
        b = random.choice(boxes)
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        cx += random.uniform(-0.45, 0.45) * S / scale
        cy += random.uniform(-0.45, 0.45) * S / scale
    else:
        cx, cy = random.uniform(0, w), random.uniform(0, h)
    c, s = math.cos(ang) * scale, math.sin(ang) * scale
    M = np.array([[c * ax, -s, 0], [s * ax, c, 0]], np.float64)
    M[:, 2] = np.array([S / 2, S / 2]) - M[:, :2] @ [cx, cy]
    img = cv2.warpAffine(img, M, (S, S), flags=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR,
                         borderValue=tuple(random.randint(0, 160) for _ in range(3)))
    out = []
    for x0, y0, x1, y1 in boxes:
        p = np.array([[x0, y0, 1], [x1, y0, 1], [x1, y1, 1], [x0, y1, 1]]) @ M.T
        nx0, ny0, nx1, ny1 = p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()
        area = (nx1 - nx0) * (ny1 - ny0)
        cxs = np.clip([nx0, nx1], 0, S)
        cys = np.clip([ny0, ny1], 0, S)
        vis = (cxs[1] - cxs[0]) * (cys[1] - cys[0])
        if area > 1 and vis / area > 0.35 and cxs[1] - cxs[0] > 5 and cys[1] - cys[0] > 4:
            out.append([cxs[0], cys[0], cxs[1], cys[1]])
    if random.random() < 0.5:
        img = img[:, ::-1]
        out = [[S - b[2], b[1], S - b[0], b[3]] for b in out]
    img = img.astype(np.float32)
    img = img * math.exp(random.gauss(0, 0.25)) + random.gauss(0, 12)
    if random.random() < 0.5:
        g = img.mean(2, keepdims=True)
        img = g + (img - g) * random.uniform(0.2, 1.4)
    if random.random() < 0.3:  # смаз движения
        k = random.randint(3, 9)
        ker = np.zeros((k, k), np.float32)
        cv2.line(ker, (0, random.randint(0, k - 1)), (k - 1, random.randint(0, k - 1)), 1)
        img = cv2.filter2D(img, -1, ker / max(ker.sum(), 1))
    if random.random() < 0.2:
        img = img + np.random.randn(S, S, 1).astype(np.float32) * random.uniform(3, 14)
    if random.random() < 0.12:  # блик
        c = (random.randint(0, S), random.randint(0, S))
        m = np.zeros((S, S, 1), np.float32)
        cv2.circle(m, c, random.randint(15, 60), 1, -1)
        img = img + cv2.GaussianBlur(m, (0, 0), 14)[..., None] * random.uniform(60, 180)
    return np.clip(img, 0, 255).astype(np.uint8).copy(), np.array(out, np.float32).reshape(-1, 4)


def targets(boxes):
    n = S // 8
    heat = np.zeros((n, n), np.float32)
    reg = np.zeros((4, n, n), np.float32)
    w = np.zeros((n, n), np.float32)
    yy, xx = np.mgrid[0:n, 0:n]
    for x0, y0, x1, y1 in sorted(boxes.tolist(), key=lambda b: -(b[2] - b[0]) * (b[3] - b[1])):
        cx, cy = (x0 + x1) / 16 - 0.5, (y0 + y1) / 16 - 0.5
        ix, iy = min(n - 1, max(0, round(cx))), min(n - 1, max(0, round(cy)))
        sx, sy = max(0.5, (x1 - x0) / 8 * 0.13), max(0.5, (y1 - y0) / 8 * 0.13)
        g = np.exp(-((xx - ix) ** 2 / (2 * sx ** 2) + (yy - iy) ** 2 / (2 * sy ** 2)))
        heat = np.maximum(heat, g)
        px, py = xx * 8 + 4, yy * 8 + 4
        inside = (g > 0.35) & (px > x0) & (px < x1) & (py > y0) & (py < y1)
        inside[iy, ix] = True
        for i, d in enumerate((px - x0, py - y0, x1 - px, y1 - py)):
            reg[i][inside] = np.maximum(d[inside], 0.5)
        w[inside] = g[inside]
    return heat, reg, w


class Tags(Dataset):
    def __init__(self, rows):
        self.rows = rows

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        cv2.setNumThreads(1)
        _, _, jpg, boxes = self.rows[i]
        img = cv2.cvtColor(cv2.imdecode(np.frombuffer(jpg, np.uint8), 1), cv2.COLOR_BGR2RGB)
        img, boxes = augment(img, boxes)
        return (torch.from_numpy(img).permute(2, 0, 1), *map(torch.from_numpy, targets(boxes)))


def loss_fn(out, heat, reg, w):
    p = out[:, 0].float().sigmoid().clamp(1e-4, 1 - 1e-4)
    pos = heat.eq(1)
    n = pos.sum().clamp(min=1)
    lh = -(torch.where(pos, (1 - p) ** 2 * p.log(), (1 - heat) ** 4 * p ** 2 * (1 - p).log())).sum() / n
    d = out[:, 1:].float().clamp(-4, 7).exp() * 4
    ih = torch.minimum(d[:, 1], reg[:, 1]) + torch.minimum(d[:, 3], reg[:, 3])
    iw = torch.minimum(d[:, 0], reg[:, 0]) + torch.minimum(d[:, 2], reg[:, 2])
    inter = ih * iw
    union = (d[:, 0] + d[:, 2]) * (d[:, 1] + d[:, 3]) + (reg[:, 0] + reg[:, 2]) * (reg[:, 1] + reg[:, 3]) - inter
    eh = torch.maximum(d[:, 1], reg[:, 1]) + torch.maximum(d[:, 3], reg[:, 3])
    ew = torch.maximum(d[:, 0], reg[:, 0]) + torch.maximum(d[:, 2], reg[:, 2])
    giou = inter / union.clamp(min=1e-3) - (eh * ew - union) / (eh * ew).clamp(min=1e-3)
    return lh + 1.5 * ((1 - giou) * w).sum() / w.sum().clamp(min=1)


def decode(out, thr=0.2, iou=0.45):
    """[5,h,w] -> [[x0,y0,x1,y1,score]]"""
    ys, xs = np.where(out[0] > thr)
    b = [[x * 8 + 4 - out[1, y, x], y * 8 + 4 - out[2, y, x], x * 8 + 4 + out[3, y, x], y * 8 + 4 + out[4, y, x], out[0, y, x]]
         for y, x in zip(ys, xs)]
    b.sort(key=lambda r: -r[4])
    keep = []
    for r in b:
        if all(box_iou(r, k) < iou for k in keep):
            keep.append(r)
    return keep


def box_iou(a, b):
    iw, ih = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def evaluate(net, rows, side=640, thrs=(0.3, 0.4, 0.5)):
    exp = Exported(net).eval()
    res = {t: [0, 0, 0] for t in thrs}
    scored, total = [], 0
    for _, _, jpg, gt in rows:
        img = cv2.cvtColor(cv2.imdecode(np.frombuffer(jpg, np.uint8), 1), cv2.COLOR_BGR2RGB)
        s = side / max(img.shape[:2])
        img = cv2.resize(img, None, fx=s, fy=s)
        h, w = (img.shape[0] + 31) // 32 * 32, (img.shape[1] + 31) // 32 * 32
        pad = np.zeros((h, w, 3), np.uint8)
        pad[:img.shape[0], :img.shape[1]] = img
        with torch.no_grad():
            out = exp(torch.from_numpy(pad).permute(2, 0, 1)[None].float())[0].numpy()
        det = decode(out, 0.05)
        used = set()
        total += len(gt)
        for d in det:
            best, bi = 0, -1
            for i, g in enumerate(gt * s):
                v = box_iou(d, g)
                if v > best and i not in used:
                    best, bi = v, i
            ok = best >= 0.5
            if ok:
                used.add(bi)
            scored.append((d[4], ok))
            for t in thrs:
                if d[4] >= t:
                    res[t][0 if ok else 1] += 1
    scored.sort(reverse=True)
    tp = np.cumsum([o for _, o in scored])
    rec, prec = tp / max(total, 1), tp / np.arange(1, len(tp) + 1)
    prec = np.maximum.accumulate(prec[::-1])[::-1]
    ap = float(np.sum(np.diff(np.concatenate([[0], rec])) * prec))
    return ap, {t: (round(a / max(a + b, 1), 3), round(a / max(total, 1), 3)) for t, (a, b, _) in res.items()}


def main():
    data, weights, out = sys.argv[1:4]
    epochs = int(sys.argv[4]) if len(sys.argv) > 4 else 30
    rows = pickle.load(open(data, "rb"))
    train = [r for r in rows if r[1] == "train"]
    val = [r for r in rows if r[1] == "val"]
    torch.manual_seed(1); random.seed(1); np.random.seed(1)
    val_quick = random.sample(val, min(80, len(val)))
    net = TagDetector(weights=weights).to(memory_format=torch.channels_last)
    ema = TagDetector()
    ema.load_state_dict(net.state_dict())
    body = list(net.body.parameters())
    ids = {id(p) for p in body}
    opt = torch.optim.AdamW([{"params": body, "lr": 6e-4}, {"params": [p for p in net.parameters() if id(p) not in ids], "lr": 2e-3}],
                            weight_decay=1e-2)
    dl = DataLoader(Tags(train), 16, shuffle=True, num_workers=2, drop_last=True, persistent_workers=True)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, [6e-4, 2e-3], total_steps=epochs * len(dl), pct_start=0.1)
    mean = torch.tensor([123.675, 116.28, 103.53]).view(1, 3, 1, 1)
    std = torch.tensor([58.395, 57.12, 57.375]).view(1, 3, 1, 1)
    step = 0
    for ep in range(epochs):
        net.train(); t0 = time.time(); tot = 0
        for x, *t in dl:
            x = ((x.float() - mean) / std).contiguous(memory_format=torch.channels_last)
            loss = loss_fn(net(x), *t)
            opt.zero_grad(); loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step(); sched.step(); step += 1; tot += loss.item()
            k = min(0.998, (1 + step) / (10 + step))
            with torch.no_grad():
                for a, b in zip(ema.state_dict().values(), net.state_dict().values()):
                    a.mul_(k).add_(b, alpha=1 - k) if a.dtype.is_floating_point else a.copy_(b)
        ema.eval()
        full = ep == epochs - 1
        msg = ""
        if full or ep % 3 == 2:
            for s in ("off", "shat"):
                ap, pr = evaluate(ema, [r for r in (val if full else val_quick) if r[0] == s])
                msg += f" | {s} AP50={ap:.3f} P/R={pr}"
        torch.save(ema.state_dict(), f"{out}/detector.pt")
        print(f"эпоха {ep + 1}: loss {tot / len(dl):.3f}, {time.time() - t0:.0f} c{msg}", flush=True)


if __name__ == "__main__":
    main()
