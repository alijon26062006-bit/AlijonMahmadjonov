"""Download only the public GLO-90 tiles read by taj_map.py. See TAJIKISTAN.md."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import subprocess
from PIL import Image

BASE = 'https://copernicus-dem-90m.s3.amazonaws.com'

def fetch(pair):
    lat, lon = pair
    key = f'Copernicus_DSM_COG_30_N{lat:02}_00_E{lon:03}_00_DEM'
    path = directory / f'{lat}-{lon}.tif'
    temp = path.with_suffix('.part')
    if not path.exists():
        subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '150',
                        f'{BASE}/{key}/{key}.tif', '-o', str(temp)], check=True)
    source = path if path.exists() else temp
    with Image.open(source) as img:
        if img.size != (1200, 1200) or img.mode != 'F':
            raise ValueError(source)
        img.load()
    if source != path:
        temp.replace(path)
    return path

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(exist_ok=True, parents=True)
    tiles = [(j,i) for j in range(36,42) for i in range(67,76) if j<41 or i<71]
    with ThreadPoolExecutor(4) as pool:
        for path in pool.map(fetch, tiles):
            print(path, flush=True)
