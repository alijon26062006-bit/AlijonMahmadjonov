"""Дописывает участки трассы и ворота в online/web/data/regions.json: python road_regions.py <папка с varzob/ zarafshon/ istaravshan/>"""
import json, math, pickle, sys; from pathlib import Path; import numpy as np
src = Path(sys.argv[1]); root = Path(__file__).resolve().parents[2]; geo = json.loads((root / "race/tools/regions.json").read_text()); F = root / "online/web/data/regions.json"; ALL = json.loads(F.read_text()); L, REST = ALL[:2], ALL[5:]; KEEP = [[g for g in q.get("gates", []) if g["to"] > 4] for q in L]  # районы и ворота, которые добавлены не здесь (аэропорт), остаются
for q in L: q.pop("gates", None)
LEG = [("varzob", "Варзобское ущелье", "UTDD", "М34: от Душанбе до тоннеля Истиқлол", .47, 1), ("zarafshon", "Айни и Зеравшан", "UTDD", "М34: от Истиқлола до тоннеля Шахристан", .5, 1), ("istaravshan", "Истаравшан", "UTDL", "М34: от Шахристана до Худжанда", .55, 1)]
G = {k: pickle.load(open(src / k / "road.pkl", "rb")) for k, *_ in LEG}
def at(k, s):
    g = G[k]; R, sr = g["R"], g["sr"]; s = s if s >= 0 else sr[-1] + s; f = lambda q: np.array([np.interp(q, sr, R[:, 0]), np.interp(q, sr, R[:, 1])]); d = f(s + 3) - f(s - 3); return f(s), d / np.hypot(*d)
yaw = lambda d: round(math.atan2(-d[0], -d[1]), 3)
def move(p, a, b): return (((p[0] / (math.cos(math.radians(geo[a]["lat0"])) * 111320) + geo[a]["lon0"]) - geo[b]["lon0"]) * math.cos(math.radians(geo[b]["lat0"])) * 111320, (geo[b]["lat0"] - (geo[a]["lat0"] - p[1] / 110574)) * 110574)
gate = lambda p, d, to, k, name, via, sign: dict(x=round(float(p[0]), 1), z=round(float(p[1]), 1), yaw=yaw(d), to=to, k=k, name=name, via=via, sign=sign)
TOWN = dict(varzob=["Варзоб", "Чорбоғ", "Пуғус", "Ҳушёри", "Бакавули Нав"], zarafshon=["Айнӣ", "Зарафшон", "Сарвода", "Хушекат", "Сангистон", "Пете"], istaravshan=["Истаравшан", "Нов", "Куркат", "Зархез", "Деҳмой", "Гулистон"])
rows = []
for i, (k, name, wx, sub, m, side) in enumerate(LEG):
    p0, d0 = at(k, 45); p1, d1 = at(k, -45); g = G[k]; s = float(np.interp(m, [0, 1], [0, g["sr"][-1]])); vill = g["vill"]; tun = g["tun"]
    j = min((q for q in range(40, len(g["sr"]) - 40, 4) if vill[q] and not any(a - 60 < g["sr"][q] < b + 60 for a, b in tun)), key=lambda q: abs(g["sr"][q] - s)); p, d = at(k, float(g["sr"][j])); n = np.array([-d[1], d[0]]); c = p + n * 2.2
    rows.append(dict(name=name, map="map_" + k, places=f"data/places_{k}.json", wx=wx, road=1, sub=sub, menu=[round(float(c[0]), 1), round(float(c[1]), 1), yaw(d), round(yaw(d) + .75, 2)], start=[], spots=[], gates=[
        gate(p0, -d0, [0, 2, 3][i], [0, 1, 1][i], ["Душанбе", "Тоннель Истиқлол", "Тоннель Шахристан"][i], ["Въезд в столицу", "За тоннелем — Варзоб и Душанбе", "За тоннелем — Айни и Зеравшан"][i], [["ДУШАНБЕ"], ["НАҚБИ ИСТИҚЛОЛ", "ДУШАНБЕ"], ["НАҚБИ ШАҲРИСТОН", "АЙНӢ"]][i]),
        gate(p1, d1, [3, 4, 1][i], [0, 0, 0][i], ["Тоннель Истиқлол", "Тоннель Шахристан", "Худжанд"][i], ["За тоннелем — Айни и Зеравшан", "За тоннелем — Истаравшан и Худжанд", "Въезд в город"][i], [["НАҚБИ ИСТИҚЛОЛ", "ХУҶАНД"], ["НАҚБИ ШАҲРИСТОН", "ХУҶАНД"], ["ХУҶАНД"]][i])]))
p, d = at("varzob", 65); L[0]["gates"] = [gate(move(p, "varzob", "dushanbe"), d, 2, 0, "Трасса на Худжанд", "Варзобское ущелье, дорога М34", ["ВАРЗОБ", "ХУҶАНД 296"])]
p, d = at("istaravshan", -65); L[1]["gates"] = [gate(move(p, "istaravshan", "khujand"), -d, 4, 1, "Трасса на Душанбе", "Истаравшан, дорога М34", ["ИСТАРАВШАН", "ДУШАНБЕ 296"])]
for r in rows:
    k = r["map"][4:]; P = json.loads((root / "online/web" / r["places"]).read_text()); r["spots"] = [[n, x, z] for t in TOWN[k] for n, c, x, z in P if n == t][:6]; r["start"] = [q[1:] for q in r["spots"][:4]]  # начинаем в сёлах: там есть кого подвезти
for q, g in zip(L, KEEP): q["gates"] += g
F.write_text("[" + ",\n ".join(json.dumps(q, ensure_ascii=False) for q in L + rows + REST) + "]\n"); print(F.read_text())
