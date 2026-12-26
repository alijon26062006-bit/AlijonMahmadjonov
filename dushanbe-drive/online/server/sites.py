#!/usr/bin/env python3
"""Хранитель сайтов: несколько сайтов живут в одном веб-сервере (Caddy в контейнере Averix), и настройка одного
стирала другие. Раз в полминуты сверяет живые настройки с сохранёнными и возвращает пропавшее без перезапуска.
  sites.py            сверить и вернуть пропавшее
  sites.py list       что бережёт
  sites.py forget ИМЯ больше не возвращать сайт (например donathub.com)
Настройки самого Averix не трогает. Пустой или сломанный результат Caddy не примет и останется на прежних."""
import fcntl, json, os, subprocess, sys

DIR = os.environ.get('SITES', '/opt/averix-sites')
WEB = os.environ.get('WEB', 'averix-web-1')
SAVE = os.path.join(DIR, 'sites.json')
GAME = os.path.join(DIR, 'game.json')      # {"host": "averix.dev", "path": "dcdriver"}, пишет averix.sh


def run(*a, data=None):
    return subprocess.run(a, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=40)


def docker(*a, data=None):
    p = run('docker', *a, data=data)
    if p.returncode:
        raise SystemExit('docker %s: %s' % (a[0], p.stderr.decode(errors='replace').strip()[-300:]))
    return p.stdout.decode()


def load(path, default):
    try:
        with open(path, encoding='utf8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def store(path, x):
    t = path + '.new'
    with open(os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf8') as f:
        json.dump(x, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(t, path)


def hosts(route):
    return sorted({h for m in route.get('match') or [] for h in m.get('host') or []})


def paths(route):
    return {p for m in route.get('match') or [] for p in m.get('path') or []}


def game_route(g):
    p = '/' + g['path']
    return {'match': [{'host': [g['host']], 'path': [p, p + '/*']}], 'terminal': True, 'handle': [{'handler': 'subroute', 'routes': [
        {'handle': [{'handler': 'headers', 'response': {'deferred': True, 'delete': ['Server'], 'set': {
            'Strict-Transport-Security': ['max-age=31536000; includeSubDomains'], 'X-Content-Type-Options': ['nosniff'],
            'Referrer-Policy': ['strict-origin-when-cross-origin']}}}]},
        {'match': [{'path': [p]}], 'handle': [{'handler': 'static_response', 'status_code': 308, 'headers': {'Location': [p + '/']}}]},
        {'handle': [{'handler': 'rewrite', 'strip_path_prefix': p},
                    {'handler': 'reverse_proxy', 'upstreams': [{'dial': 'dushanbe:8090'}]}]}]}]}


def main():
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    lock = open(os.path.join(DIR, 'lock'), 'w')
    fcntl.flock(lock, fcntl.LOCK_EX)
    save = load(SAVE, {'own': [], 'routes': [], 'nets': []})
    game = load(GAME, None)
    if sys.argv[1:2] == ['list']:
        for r in save['routes']:
            print(' '.join(hosts(r)))
        if game:
            print('%s/%s (игра)' % (game['host'], game['path']))
        return
    if sys.argv[1:2] == ['forget'] and len(sys.argv) > 2:
        save['routes'] = [r for r in save['routes'] if sys.argv[2] not in hosts(r)]
        save.setdefault('forgot', []).append(sys.argv[2])
        store(SAVE, save)
        print('Забыл', sys.argv[2])
        return
    state = run('docker', 'inspect', '-f', '{{.State.Running}} {{json .NetworkSettings.Networks}} {{json .Config.Env}}', WEB)
    if state.returncode or not state.stdout.startswith(b'true'):
        return  # веб-сервера сейчас нет: поднимет Averix, тогда и вернём
    dec = json.JSONDecoder()
    text = state.stdout.decode()[5:]
    nets, n = dec.raw_decode(text)
    env = dict(e.split('=', 1) for e in dec.raw_decode(text[n + 1:])[0] if '=' in e)
    own = {env[k] for k in ('SITE_HOST', 'ADMIN_HOST', 'API_HOST') if env.get(k)}
    if not own:
        raise SystemExit('не вижу адресов Averix в контейнере, ничего не меняю')

    # игру могли убрать вместе с её файлом, когда Averix ставили заново
    if game and run('docker', 'inspect', 'averix-dushanbe-1').returncode and os.path.isfile(game['dir'] + '/docker-compose.yml'):
        ov = game['dir'] + '/docker-compose.override.yml'
        if not os.path.exists(ov):
            with open(os.path.join(DIR, 'override.yml'), encoding='utf8') as f, open(ov, 'w', encoding='utf8') as t:
                t.write(f.read())
        p = subprocess.run(['docker', 'compose', '--env-file', game['env'], 'up', '-d', '--no-build', '--no-deps', 'dushanbe'],
                           cwd=game['dir'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120)
        print('Вернул игру' if not p.returncode else 'Игра не запустилась: ' + p.stderr.decode(errors='replace')[-300:])

    # соседние сети: без них сайт есть, а до программы не дойти
    for net in nets:
        if net not in save['nets'] and net != 'averix_default':
            save['nets'].append(net)
    have = set(docker('network', 'ls', '--format', '{{.Name}}').split())
    for net in save['nets']:
        if net not in nets and net in have:
            docker('network', 'connect', net, WEB)
            print('Вернул сеть', net)

    live = json.loads(docker('exec', WEB, 'wget', '-qO-', 'http://127.0.0.1:2019/config/') or 'null')
    servers = ((live or {}).get('apps', {}).get('http') or {}).get('servers') or {}
    srv = next((s for s in servers.values() if ':443' in s.get('listen', [])), None)
    if not srv or not any(own & set(hosts(r)) for r in srv.get('routes', [])):
        raise SystemExit('живые настройки Averix не похожи на обычные, ничего не меняю')
    routes = srv['routes']
    # игру убрали: её адрес возвращается сайту биржи
    gone = [x for x in routes if not game and save.get('game') and '/%s/*' % save['game'] in paths(x)]
    routes = [x for x in routes if x not in gone]
    alien = [r for r in routes if hosts(r) and not own & set(hosts(r))]
    seen = {h for r in alien for h in hosts(r)}

    # живое главнее сохранённого: сайт могли перенастроить
    forgot = [h for h in save.get('forgot', []) if h not in seen]
    kept = [r for r in save['routes'] if not seen & set(hosts(r))]
    new = {**save, 'own': sorted(own), 'routes': alien + kept, 'forgot': forgot, 'game': game['path'] if game else save.get('game')}
    if new != load(SAVE, None):
        store(SAVE, new)

    add = list(kept)
    if game and not any(('/%s/*' % game['path']) in paths(r) and game['host'] in hosts(r) for r in routes):
        add.insert(0, game_route(game))
    if not add and not gone:
        return
    srv['routes'] = add + routes
    docker('exec', '-i', WEB, 'sh', '-c', 'umask 077; cat > /tmp/sites.json && caddy reload --config /tmp/sites.json; r=$?; rm -f /tmp/sites.json; exit $r',
           data=json.dumps(live).encode())
    if add:
        print('Вернул:', ', '.join(' '.join(hosts(r)) + (' (игра)' if r.get('match', [{}])[0].get('path') else '') for r in add))


main()
