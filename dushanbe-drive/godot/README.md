# DUSHANBE DRIVE 2 — проспект Рудаки (Godot 4.6.3)

Одна улица, сделанная подробно: живые игроки, рукопожатие, голос рядом, машины. До 32 игроков.

## Сервер одной командой (Ubuntu/Debian)

    curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/godot/server/server.sh | sudo bash

В конце команда печатает адрес: его вводят в игре в поле «Сервер в интернете». Свой firewall сервера (ufw, firewalld, iptables) она открывает сама, потом 2 минуты ждёт вход с телефона и говорит, доходят ли пакеты. Firewall в панели хостинга открывают вручную: входящие **UDP 7788**.
Повторный запуск обновляет сервер. Журнал: `journalctl -u dushanbe-drive -f`. Удалить: `systemctl disable --now dushanbe-drive; rm -rf /opt/dushanbe-drive /etc/systemd/system/dushanbe-drive.service`.

Без сервера: оба телефона в одном Wi-Fi, первый нажимает «Создать игру на этом телефоне», у второго она появляется в списке.

## Сборка

    GODOT=/путь/godot ./build.sh server          # server/dushanbe-server.pck
    GODOT=/путь/godot KEYS=/папка/ключей ./build.sh apk   # подписанный APK (arm64)

Ключ подписи в репозиторий не кладётся.

## Проверки

    godot --headless --path game -- --server
    godot --headless --path game -- --test=play --role=a --join=127.0.0.1   # и второй с --role=b
    godot --headless --path game -- --test=rules     # голос, слышимость, защита от читов
    godot --headless --path game -- --test=phys      # машина
    python3 game/test/badnet.py 7799 7788 70 20 5    # плохая связь: задержка, разброс, потери %

## Что настоящее, а что нет

- По карте (OpenStreetMap, Overture) и рельефу (Copernicus): дороги, контуры и высота зданий, горы на горизонте.
- Типовое, придуманное: оформление фасадов, вывески, плитка, скамейки, номера машин.
- Прохожие с пометкой «(бот)» — не люди. Светофоры пока мигают жёлтым и движение не регулируют.
- Голос не шифруется и не записывается; сервер только пересылает его тем, кто ближе 32 м или в той же машине.

Лицензии моделей и текстур: `game/nature/LICENSES.txt`, раздел «Настройки» в игре.
