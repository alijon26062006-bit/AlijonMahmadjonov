#!/usr/bin/env python3
# Включить вход через Google командой, без страницы управления. Запускает averix.sh:  … | sudo GOOGLE=<Client ID> bash
# Ключ магазина читается из файла на этом же сервере и никуда не выводится. Остальные настройки магазина (карта, связь) остаются.
import http.client, json, re, socket, ssl, sys

def main(host, path, data, gid, port='443'):
    if not re.fullmatch(r'[\w-]{10,100}\.apps\.googleusercontent\.com', gid, re.A):
        return 'это не Client ID: он заканчивается на .apps.googleusercontent.com. Client secret сюда не нужен'
    with open(data + '/shop.key') as f:
        key = f.read().strip()
    tls = port == '443'

    def ask(way, u, body=None):
        c = http.client.HTTPConnection(host, timeout=10)
        s = socket.create_connection(('127.0.0.1', int(port)), 10)  # сервер спрашивает сам себя, минуя интернет
        c.sock = ssl.create_default_context().wrap_socket(s, server_hostname=host) if tls else s
        try:
            c.request(way, path + u, None if body is None else json.dumps(body), {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key} if way == 'POST' else {})
            v = json.loads(c.getresponse().read())
        finally:
            c.close()
        if not v.get('ok'):
            raise RuntimeError(v.get('error') or 'сервер игры отказал')
        return v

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
