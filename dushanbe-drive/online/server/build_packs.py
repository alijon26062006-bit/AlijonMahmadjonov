"""Prepare compressed map transfers before starting the static file server."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory


CITY_PART = 512 * 1024
TILE_BATCH = 768 * 1024


def entry(web, path):
    body = path.read_bytes()
    url = path.relative_to(web).with_suffix('').as_posix()
    return url, hashlib.sha1(body).hexdigest()[:16], body


def build(web):
    web = Path(web)
    target = web / 'packs'
    if target.is_symlink():
        raise ValueError('Refusing to write through a symlink')
    packs = []
    with TemporaryDirectory(dir=web, prefix='.build-packs-') as temp:
        stage = Path(temp)

        def write(name, payload, parts):
            # .bin is served with Content-Encoding gzip. Add a deterministic
            # outer wrapper so fetch() receives the original compressed bytes.
            with (stage / (name + '.bin.gz')).open('wb') as out:
                with gzip.GzipFile(filename='', mode='wb', fileobj=out,
                                   compresslevel=0, mtime=0) as wrapped:
                    wrapped.write(payload)
            packs.append(['packs/' + name + '.bin', parts])

        for path in sorted(web.glob('map*/city.bin.gz')):
            city = path.parent.name
            if city == 'map_tj' or not path.is_file():
                continue
            if not re.fullmatch(r'map[a-zA-Z0-9_-]*', city):
                raise ValueError('Unexpected map name ' + city)
            url, tag, body = entry(web, path)
            for offset in range(0, len(body), CITY_PART):
                part = body[offset:offset + CITY_PART]
                write(f'c-{city}-{offset // CITY_PART:03d}', part,
                      [[url, tag, offset, len(part)]])

        batch = bytearray()
        parts = []
        number = 0
        for path in sorted((web / 'map_tj').glob('*.bin.gz')):
            if not path.is_file():
                continue
            url, tag, body = entry(web, path)
            if parts and len(batch) + len(body) > TILE_BATCH:
                write(f't-{number:04d}', batch, parts)
                number += 1
                batch = bytearray()
                parts = []
            parts.append([url, tag, 0, len(body)])
            batch.extend(body)
        if parts:
            write(f't-{number:04d}', batch, parts)
        if not packs:
            raise ValueError('No maps found in ' + str(web))

        catalog = {'version': 1, 'packs': packs}
        (stage / 'catalog.json').write_text(
            json.dumps(catalog, separators=(',', ':')), encoding='utf-8')
        target.mkdir(exist_ok=True)
        names = {path.name for path in stage.glob('*.bin.gz')}
        for name in names:
            (stage / name).replace(target / name)
        (stage / 'catalog.json').replace(target / 'catalog.json')
        # Remove obsolete generated pieces only when rebuilding in place.
        for old in target.glob('*.bin.gz'):
            if old.name not in names and re.fullmatch(
                    r'(c-map[a-zA-Z0-9_-]*-\d+|t-\d+)\.bin\.gz', old.name):
                old.unlink()
    return len(packs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('web', type=Path)
    print('Пакетов карт для телефона', build(parser.parse_args().web))
