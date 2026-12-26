"""Карта Душанбе одним сжатым файлом: python pack.py <race/web/data> <online/web/map>"""
import sys, json, base64, gzip; from pathlib import Path
src, out = map(Path, sys.argv[1:]); out.mkdir(parents=True, exist_ok=True); h = json.loads((src / 'city.json').read_text())
b = b''.join(base64.b64decode(json.loads((src / f'city_{i}.json').read_text())[0]) for i in range(h['files'])); assert len(b) == h['bytes']
(out / 'city.bin.gz').write_bytes(gzip.compress(b, 9, mtime=0)); h.pop('files'); h.pop('size'); NAMES = {'Rudaki-Allee': 'хиёбони Рӯдакӣ', 'Karaboev Avenue': 'хиёбони Қарабоев', 'Sokak Depovskaya': 'кӯчаи Деповская', 'Hamza Hakimzoda Street': 'кӯчаи Ҳамза Ҳакимзода'}; h['names'] = [NAMES.get(n, n) for n in h['names']]; (out / 'city.json').write_text(json.dumps(h, ensure_ascii=False, separators=(',', ':'))); print(len(b), (out / 'city.bin.gz').stat().st_size)
