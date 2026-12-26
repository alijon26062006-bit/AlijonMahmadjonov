# DUSHANBE DRIVE: город онлайн

Сетевая игра в браузере на карте Душанбе. Открыл ссылку, нажал «Старт» и сразу попал в общий город к другим игрокам: без комнат, адресов и установки. Работает на телефоне и на компьютере с клавиатурой.

## Запустить на своём сервере

Ubuntu 22 или Debian 12 и новее, открытые порты 80 и 443:

    curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/online/server/install.sh | sudo bash

В конце напечатается адрес, его и отправляют игрокам.

- Свой домен: `… | sudo DOMAIN=game.example.tj bash`
- Без https, микрофона не будет: `… | sudo HTTPS=0 bash`, порт 8090
- Обновить: та же команда ещё раз. Журнал: `journalctl -u dushanbe-city -f`
- Если порты заняты другой программой, установка остановится и ничего не изменит.

Микрофон браузеры разрешают только по https, поэтому ставится Caddy и бесплатный сертификат. На своём компьютере: `node server/server.js 8080`, адрес `http://localhost:8080`.

Нагрузка в замере: 80 игроков — около 8 % одного ядра и 120 МБ памяти, каждому игроку идёт около 14 КБ/с без голоса. В одном городе до 40 человек, следующие попадают в такой же второй (`CITY_MAX`).

## Поставить на сайт Averix: averix.dev/dcdriver

На том сервере, где работает Averix, от root:

```
curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/online/server/averix.sh | sudo bash
```

Повторный запуск обновляет игру, `sudo REMOVE=1 bash` в конце команды убирает её. Код, база и настройки Averix не меняются: рядом с его `docker-compose.yml` появляется `docker-compose.override.yml`, который переживает обновления биржи. Игра работает в отдельном контейнере без доступа к базе и API. Если после подключения сайт или игра не отвечают, скрипт сам возвращает всё как было.

Игра и биржа оказываются на одном домене, а вход в Averix хранится в браузере на этом домене. Поэтому сервер отдаёт страницу игры с Content-Security-Policy: чужой код в ней не запускается и наружу она ничего не отправляет. Ослаблять это правило нельзя. Отдельный поддомен был бы ещё надёжнее.

## Что есть

- Поездка на одиннадцати машинах, от «шестёрки» до W212: передачи, ручник, занос, поворотники, аварийка, фары, сигнал, вид из салона, бензин и заправки.
- Двери открываются, человек обходит машину, садится, закрывает дверь и заводит мотор. Водитель держит руль и перехватывает его, ноги на педалях; водителя видят и другие игроки.
- Коробка на выбор: автомат, ручная, ручная со сцеплением (без сцепления глохнет и хрустит). Обороты и звук считаются по передаче и числу цилиндров.
- Салон с настоящими зеркалами (на среднем качестве и выше), вид от первого лица пешком.
- Капот открывается у ВАЗ-2106, ВАЗ-2107 и Волги, багажник или борт ещё у BMW и Amarok.
- Пешком: ходьба, бег, прыжок, разговор с прохожими, рукопожатие, можно попроситься в машину к другому игроку.
- Голос через микрофон слышен игрокам ближе 45 м.
- Такси с заказами и навигатором, карта с поиском, гараж, уровни.
- Дороги: разметка, красно-белые переходы, знаки, светофоры с отсчётом. Нарушения замечают камеры, патруль ГАИ может догнать и остановить.
- Авария: вмятины, трещины на стёклах, разбитые фары, отскочивший капот, обломки. После удара машину уводит в сторону и мотор слабеет. Ремонт за деньги, приезжает скорая 103.
- Время, солнце и погода настоящие, душанбинские; обновление раз в 10 минут.

Патруль, скорая и прохожие у каждого игрока свои; общие для всех — игроки и поток машин.

## Что настоящее, а что условное

Улицы и очертания домов взяты из карты. Рельеф, отделка стен, места знаков, лимиты скорости и ходовые качества машин приблизительные. Деньги, штрафы, документы и сотрудники служб только игровые и не связаны с государством. Суммы штрафов придуманы.

## Устройство

`web/` — игра (Three.js, без сборки), `server/` — сервер без сторонних пакетов (Node 12.20 и новее) и установка, `tools/` — подготовка карты.

Карта: © участники OpenStreetMap (ODbL), Overture Maps Foundation; высоты Copernicus DEM. Погода: METAR UTDD, Aviation Weather Center, NOAA. Люди: Microsoft Rocketbox (MIT). Движок: Three.js (MIT).

### Модели машин

Все модели взяты с Sketchfab (через набор Objaverse), лицензия [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Они изменены: упрощены, очищены от грязи и надписей, перекрашены, у ВАЗ-2107 и W124 салон взят от соседних моделей. Готовые файлы собирает `tools/car.mjs` по настройкам `tools/cars.cfg.mjs`. Названия марок принадлежат владельцам, игра с ними не связана. Тот же список есть в игре, в окне «Об игре».

| Файл | Машина | Модель | Автор |
| --- | --- | --- | --- |
| `vaz2106` | ВАЗ-2106 | [VAZ-2106](https://sketchfab.com/3d-models/a73b3cdeddd846209bf7c73d5f04d20f) | domhathair |
| `vaz2107` | ВАЗ-2107 | [Old Car - VAZ 2107](https://sketchfab.com/3d-models/91270dab9d1a47c7ba7ffaaf8c8b0beb) | prephonat |
| `nexia` | Daewoo Nexia | [Daewoo - Nexia/Cielo](https://sketchfab.com/3d-models/90006f59fd594d2b95f1469f651491f1) | SevKa |
| `volga` | ГАЗ-24 | [(Low-poly) GAZ-24 Volga (free download)](https://sketchfab.com/3d-models/784ffea507354f70adf94d7fe0fd4b2a) | KrStolorz |
| `corolla` | Toyota Corolla | [Toyota Corolla (KE80)](https://sketchfab.com/3d-models/2b30faa611e64177a94a69098d27d1fb) | remtromol |
| `w124` | Mercedes W124 | [Mercedes-Benz E-class W124 (unfinished)](https://sketchfab.com/3d-models/4b468dbe4b6d4ca994bc7066b90781e2) | San.Dro |
| `tucson` | Hyundai Tucson | [2015 Hyundai Tucson](https://sketchfab.com/3d-models/7674a3bd168a451daf73fc0a33d39589) | razor24 |
| `e34` | BMW E34 | [(Low-poly) BMW E34 (free download)](https://sketchfab.com/3d-models/1baa016f2c814cd7ace8ea86a927fa4a) | KrStolorz |
| `amarok` | Volkswagen Amarok | [(Low-poly) Volkswagen Amarok (free download)](https://sketchfab.com/3d-models/7d4c472ba3244d5a8f99cf72f83ae9e8) | KrStolorz |
| `tesla` | Tesla Model 3 | [Tesla M3 model](https://sketchfab.com/3d-models/3a602469d7874d1397efa67182198705) | wintrez |
| `w212` | Mercedes W212 | [Mercedes E Class W212](https://sketchfab.com/3d-models/119c5e10733142b197aa53b86f6aeb04) | better_peter |
| `sedan` | Седан в потоке | [Generic sedan 2010 - Low poly model](https://sketchfab.com/3d-models/7fd6e15785fa4aa9bfd6e31eb7c97ba6) | DanielZhabotinsky |
| `truck` | Фургон | [Light Commercial Truck '07- Low poly model](https://sketchfab.com/3d-models/3be03b6a43aa41898c9ca806b8787052) | DanielZhabotinsky |
| `bus` | Автобус ПАЗ | [Bus PAZ](https://sketchfab.com/3d-models/e36f7c642f344eaa849db4c0312ef7e2) | slavashatrovoy |
| `amb` | Скорая | [Rettungswagen / Krankenwagen /  Ambulance](https://sketchfab.com/3d-models/e6c4858d34f0440394c2aa772ebaca38) | GRIP420 |
