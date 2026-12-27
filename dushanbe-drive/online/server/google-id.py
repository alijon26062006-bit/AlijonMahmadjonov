#!/usr/bin/env python3
# Включить вход через Google командой, без страницы управления. Запускает averix.sh:  … | sudo GOOGLE=<Client ID> bash
# Остальные настройки магазина (карта, связь) остаются.
import re, sys
sys.dont_write_bytecode = True
from ask import server

def main(host, path, data, gid, port='443'):
    if not re.fullmatch(r'[\w-]{10,100}\.apps\.googleusercontent\.com', gid, re.A):
        return 'это не Client ID: он заканчивается на .apps.googleusercontent.com. Client secret сюда не нужен'
    ask = server(host, path, data, port)
    old = ask('POST', '/api/admin/setup', {})['setup']
    keep = {k: old.get(k) or '' for k in ('card', 'holder', 'bank', 'support')}
    new = ask('POST', '/api/admin/settings', {**keep, 'google': gid})['setup']
    if any((new.get(k) or '') != v for k, v in keep.items()):
        return 'настройки магазина изменились, проверьте карту на странице управления'
    if ask('GET', '/net.json').get('google') != gid:
        return 'сервер игры не показал новый Client ID'

if __name__ == '__main__':
    try:
        bad = main(*sys.argv[1:])
    except ValueError:
        bad = 'сервер игры ответил непонятно, повторите команду через минуту'
    except Exception as e:
        bad = str(e) or type(e).__name__
    if bad:
        sys.exit('Google не включён: ' + bad)
    print('Проверено: вход через Google включён, кнопка появится у всех игроков.')
