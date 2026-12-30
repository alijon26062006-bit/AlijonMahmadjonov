"""python3 -B tools/qc_build_packs.py checks a temporary copy of the real maps."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'web'
GENERATOR = ROOT / 'server' / 'build_packs.py'


def generate(web):
    subprocess.run([sys.executable, '-B', str(GENERATOR), str(web)], check=True)
    return {p.name: hashlib.sha256(p.read_bytes()).digest()
            for p in (web / 'packs').iterdir()}


def verify(web):
    originals = {}
    for src in sorted(set(SOURCE.glob('map*/city.bin.gz')) |
                      set(SOURCE.glob('map_tj/*.bin.gz'))):
        path = web / src.relative_to(SOURCE)
        path.parent.mkdir(exist_ok=True)
        shutil.copyfile(src, path)
        url = path.relative_to(web).with_suffix('').as_posix()
        originals[url] = hashlib.sha1(src.read_bytes()).hexdigest()[:16]

    hashes = generate(web)
    assert generate(web) == hashes, 'Generated files changed on second run'
    catalog = json.loads((web / 'packs/catalog.json').read_text(encoding='utf-8'))
    assert catalog['version'] == 1
    positions = dict.fromkeys(originals, 0)
    tiles = []
    seen = set()
    for name, parts in catalog['packs']:
        assert name not in seen and name.startswith('packs/') and name.endswith('.bin')
        seen.add(name)
        wrapped = (web / (name + '.gz')).read_bytes()
        assert wrapped[4:8] == bytes(4)
        data = gzip.decompress(wrapped)
        assert data and parts
        cursor = 0
        for url, tag, offset, size in parts:
            src = SOURCE / (url + '.gz')
            assert positions[url] == offset and tag == originals[url]
            if url.startswith('map_tj/'):
                assert offset == 0 and size == src.stat().st_size
                assert len(data) <= 768 * 1024 or len(parts) == 1
                tiles.append(url)
            else:
                assert len(parts) == 1
                assert size == min(512 * 1024, src.stat().st_size - offset)
            with src.open('rb') as stream:
                stream.seek(offset)
                assert stream.read(size) == data[cursor:cursor + size]
            positions[url] += size
            cursor += size
        assert cursor == len(data)
    assert tiles == sorted(k for k in originals if k.startswith('map_tj/'))
    for url, offset in positions.items():
        assert offset == (SOURCE / (url + '.gz')).stat().st_size
        assert hashlib.sha1((web / (url + '.gz')).read_bytes()).hexdigest()[:16] == originals[url]
    assert len(hashes) == 1 + len(seen)
    print('OK', len(tiles), 'tiles,', len(originals) - len(tiles), 'cities,',
          len(seen), 'packs,', sum(positions.values()), 'original bytes')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        verify(Path(temp))
