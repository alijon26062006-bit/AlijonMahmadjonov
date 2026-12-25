"""Звуки игры, посчитаны формулами. python sounds.py <куда>"""
import sys, wave
import numpy as np
from pathlib import Path
O = Path(sys.argv[1]); O.mkdir(exist_ok=True); R = 32000; r = np.random.default_rng(1)
def save(n, a, k=.9): a = a / max(1e-9, np.abs(a).max()) * k; w = wave.open(str(O / f"{n}.wav"), "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(R); w.writeframes((a * 32767).astype("<i2").tobytes()); w.close()
def band(n, lo, hi, tilt=0.): f = np.fft.rfftfreq(n, 1 / R); s = np.fft.rfft(r.standard_normal(n)); s *= 1 / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 4) * np.maximum(f, 20) ** tilt; a = np.fft.irfft(s, n); return a / a.std()
n = R * 2; t = np.arange(n) / R; f0 = 50.  # мотор: вспышки четырёх цилиндров, 1500 об/мин при высоте 1
a = np.zeros(n)
for k in range(int(2 * f0)):
    at = k / f0; amp = [1, .86, .95, .8][k % 4]; q = (t - at) % 2; a += amp * np.exp(-q * 95) * (np.sin(2 * np.pi * 92 * q) + .5 * np.sin(2 * np.pi * 171 * q + .4) + .28 * np.sin(2 * np.pi * 330 * q))
a += .16 * band(n, 200, 1800, -.4) * (.6 + .4 * np.sin(2 * np.pi * f0 * t)) + .1 * np.sin(2 * np.pi * 25 * t); save("engine", np.tanh(a * 1.1))
h = sum(np.sign(np.sin(2 * np.pi * f * t)) * .4 + np.sin(2 * np.pi * f * 2 * t) * .4 + np.sin(2 * np.pi * f * 3 * t) * .3 for f in (420, 510)); save("horn", np.convolve(h, np.ones(5) / 5, "same"), .6)
m = int(R * .16); q = np.arange(m) / R; save("step", band(m, 120, 2600, -.5) * np.exp(-q * 42) * (1 - np.exp(-q * 900)) + .9 * np.sin(2 * np.pi * 88 * q) * np.exp(-q * 55), .8)
save("skid", band(n, 700, 2600, -.2) * (.8 + .2 * band(n, 2, 14)) + .5 * band(n, 950, 1250)); m = int(R * .35); q = np.arange(m) / R; save("door", band(m, 80, 1500, -.6) * np.exp(-q * 30) + np.sin(2 * np.pi * 74 * q) * np.exp(-q * 22) * 1.4)
m = R * 14; q = np.arange(m) / R; amb = .55 * band(m, 40, 420, -.9) * (.8 + .2 * np.sin(2 * np.pi * q / 14)) + .10 * band(m, 1200, 6000, -.3) * (.6 + .4 * np.sin(2 * np.pi * q * 2 / 14 + 1))
for _ in range(34):  # птицы
    at, f, c = r.uniform(0, 13), r.uniform(2600, 4600), int(r.integers(2, 7)); v = r.uniform(.05, .28)
    for k in range(c): u = q - at - k * r.uniform(.09, .14); e = np.where((u > 0) & (u < .07), np.sin(np.pi * np.clip(u / .07, 0, 1)) ** 2, 0); amb += v * e * np.sin(2 * np.pi * (f + 900 * np.sin(u * 40)) * u)
save("city", amb, .7); m = int(R * .07); q = np.arange(m) / R; save("tap", np.sin(2 * np.pi * 900 * q) * np.exp(-q * 70), .5)
