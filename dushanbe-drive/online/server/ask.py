# Запрос к серверу игры с этого же сервера. Ключ магазина читается из файла и никуда не выводится.
import http.client, json, socket, ssl


def server(host, path, data, port='443'):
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

    return ask
