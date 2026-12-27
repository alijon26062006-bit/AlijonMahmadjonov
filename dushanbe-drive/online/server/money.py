#!/usr/bin/env python3
# Начислить игроку игровые сомони командой на сервере:
#   sudo python3 /opt/dushanbe-city/app/server/money.py ID СУММА [за что]       СУММА с минусом забирает деньги
# Игрок видит начисление сразу и в «Истории денег»; действие записывается в журнал управления.
import json, os, re, sys
sys.dont_write_bytecode = True
from ask import server

SITES, DATA = os.environ.get('SITES', '/opt/averix-sites'), os.environ.get('DATA', '')


def main(who='', much='', *why):
    num, much = re.sub(r'[\s-]', '', who), re.sub(r'[\s_]', '', much)
    if not re.fullmatch(r'\d{8}', num, re.A) or not re.fullmatch(r'-?\d{1,7}', much, re.A):
        return 'нужны ID из 8 цифр и сумма, например: money.py 12345678 5000'
    with open(SITES + '/game.json') as f:
        g = json.load(f)
    ask = server(g['host'], '/' + g['path'], DATA or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) + '/data', os.environ.get('PORT_', '443'))
    show = lambda v: f'{v:,}'.replace(',', ' ')
    old = ask('POST', '/api/admin/player', {'id': num})['player']
    new = ask('POST', '/api/admin/money', {'id': num, 'sum': int(much), 'why': ' '.join(why) or 'начисление владельцем'})['player']
    print(f"Готово: {new['name'] or 'игрок без имени'}, ID {num}. Было {show(old['money'])}, стало {show(new['money'])} сомони.")


if __name__ == '__main__':
    try:
        bad = main(*sys.argv[1:])
    except PermissionError:
        bad = 'запустите через sudo'
    except FileNotFoundError as e:
        bad = f'нет файла {e.filename}'
    except ValueError:
        bad = 'сервер игры ответил непонятно. Прежде чем повторять, проверьте деньги игрока'
    except Exception as e:
        bad = str(e) or type(e).__name__
    if bad:
        sys.exit('Не начислено: ' + bad)
