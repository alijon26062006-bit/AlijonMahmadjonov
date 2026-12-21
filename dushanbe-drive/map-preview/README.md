# Душанбе 3D — прототип карты

Пробный 3D-просмотр центра Душанбе в браузере (Three.js). Это одноразовый прототип для проверки данных и внешнего вида, а не будущая игра на Unreal Engine.

## Что внутри

- `index.html`, `app.js` — сцена: рельеф, здания с окнами, дороги с разметкой, мосты, реки и озёра, парки, деревья, флагшток с флагом, горы до горизонта, режим «За рулём».
- `city.json` — подготовленные данные (координаты в дециметрах, x — восток, z — юг, начало в 38.575° с. ш., 68.7775° в. д.).
- `tools/extract_overture.py` — выгрузка слоёв Overture Maps (данные OpenStreetMap) из публичного хранилища S3.
- `tools/build_city.py` — сборка `city.json` из слоёв и модели высот.

## Как пересобрать данные

```bash
pip install pyarrow shapely rasterio scipy
python tools/extract_overture.py ov            # building, building_part, segment, water, land_use, land_cover, infrastructure
# модель высот: тайл Copernicus DEM GLO-30 N38 E068 из copernicus-dem-30m.s3.amazonaws.com
python tools/build_city.py ov dem.tif          # пишет city.json
```

## Ограничения

- Высоты у большинства зданий в OSM не указаны, поэтому оценены по площади и типу здания.
- Модель высот Copernicus включает крыши и кроны, поэтому сглажена; горы за пределами модели нарисованы процедурно.
- Охват — центр города (примерно 3,9 × 4,2 км).

## Источники и лицензии

- © OpenStreetMap contributors, ODbL — через Overture Maps Foundation (включая Microsoft ML Buildings, ODbL).
- Copernicus DEM GLO-30 © DLR e.V., © Airbus Defence and Space GmbH, предоставлено ESA/EU.
- Данные 2GIS и Google 3D Tiles не используются.
