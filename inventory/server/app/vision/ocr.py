"""Поиск и чтение строк на ценнике моделями PP-OCR через ONNX Runtime."""

from __future__ import annotations

import cv2
import numpy as np
import onnxruntime as ort
import yaml

MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def session(path, threads: int = 0) -> ort.InferenceSession:
    o = ort.SessionOptions()
    o.log_severity_level = 3
    if threads:
        o.intra_op_num_threads = threads
    return ort.InferenceSession(str(path), o, providers=["CPUExecutionProvider"])


class TextDetector:
    """DBNet: карта вероятностей текста -> повёрнутые прямоугольники строк."""

    def __init__(self, path, thresh=0.2, box_thresh=0.4, unclip=1.4, threads=0):
        self.s = session(path, threads)
        self.thresh, self.box_thresh, self.unclip = thresh, box_thresh, unclip

    def __call__(self, bgr: np.ndarray, side: int = 736) -> list[np.ndarray]:
        h, w = bgr.shape[:2]
        k = min(side / max(h, w), 4.0)
        nw, nh = max(32, round(w * k / 32) * 32), max(32, round(h * k / 32) * 32)
        x = (cv2.resize(bgr, (nw, nh)).astype(np.float32) / 255 - MEAN) / STD
        prob = self.s.run(None, {"x": x.transpose(2, 0, 1)[None]})[0][0, 0]
        mask = (prob > self.thresh).astype(np.uint8)
        quads = []
        for c in cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
            if len(c) < 3:
                continue
            (cx, cy), (rw, rh), ang = cv2.minAreaRect(c)
            if min(rw, rh) < 3:
                continue
            m = np.zeros_like(mask)
            x0, y0, cw, ch = cv2.boundingRect(c)
            cv2.drawContours(m, [c], -1, 1, -1)
            if cv2.mean(prob[y0:y0 + ch, x0:x0 + cw], m[y0:y0 + ch, x0:x0 + cw])[0] < self.box_thresh:
                continue
            d = rw * rh * self.unclip / (2 * (rw + rh)) * 2
            box = cv2.boxPoints(((cx, cy), (rw + d, rh + d), ang)) * [w / nw, h / nh]
            quads.append(order_quad(box))
        return quads


def order_quad(p: np.ndarray) -> np.ndarray:
    """Углы по часовой стрелке от левого верхнего; строка считается горизонтальной."""
    p = p[np.argsort(p[:, 0])]
    left, right = p[:2][np.argsort(p[:2, 1])], p[2:][np.argsort(p[2:, 1])]
    return np.array([left[0], right[0], right[1], left[1]], np.float32)


def crop_quad(img: np.ndarray, q: np.ndarray, height: int = 48) -> np.ndarray:
    w = max(np.linalg.norm(q[0] - q[1]), np.linalg.norm(q[3] - q[2]))
    h = max(np.linalg.norm(q[0] - q[3]), np.linalg.norm(q[1] - q[2]))
    out_w = int(np.clip(round(w * height / max(h, 1)), 8, 1600))
    m = cv2.getPerspectiveTransform(q, np.float32([[0, 0], [out_w, 0], [out_w, height], [0, height]]))
    return cv2.warpPerspective(img, m, (out_w, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


class TextReader:
    def __init__(self, path, dict_path, threads=0):
        self.s = session(path, threads)
        chars = yaml.safe_load(open(dict_path, encoding="utf-8"))["PostProcess"]["character_dict"]
        self.chars = [""] + [str(c) for c in chars] + [" "]

    def __call__(self, crops: list[np.ndarray]) -> list[tuple[str, float]]:
        out = []
        for c in crops:                       # строки разной ширины, на CPU быстрее по одной
            w = max(320, (c.shape[1] + 31) // 32 * 32)
            x = np.zeros((1, 3, 48, w), np.float32)
            x[0, :, :, :c.shape[1]] = (c.astype(np.float32) / 127.5 - 1).transpose(2, 0, 1)
            out.append(ctc_decode(self.s.run(None, {"x": x})[0][0], self.chars))
        return out


def ctc_decode(p: np.ndarray, chars: list[str]) -> tuple[str, float]:
    idx, val = p.argmax(1), p.max(1)
    keep = (idx != 0) & (np.concatenate([[True], idx[1:] != idx[:-1]]))
    if not keep.any():
        return "", 0.0
    text = "".join(chars[i] if i < len(chars) else "" for i in idx[keep])
    return text, float(val[keep].mean())


def lines_of(quads: list[np.ndarray], texts: list[tuple[str, float]]) -> list[dict]:
    out = []
    # наклон всего ценника: координаты строк поворачиваются, чтобы «выше» и «правее» имели смысл
    a = sorted(float(np.arctan2(q[1][1] - q[0][1], q[1][0] - q[0][0])) for q in quads)[len(quads) // 2] if len(quads) else 0.0
    c, d = np.cos(-a), np.sin(-a)
    turn = np.float32([[c, d], [-d, c]])
    for src, (t, s) in zip(quads, texts):
        q = src @ turn
        h = (np.linalg.norm(q[0] - q[3]) + np.linalg.norm(q[1] - q[2])) / 2
        out.append(dict(text=t, score=s, x=float(q[:, 0].min()), y=float(q[:, 1].min()),
                        w=float(np.ptp(q[:, 0])), h=float(h), quad=src))
    return out
