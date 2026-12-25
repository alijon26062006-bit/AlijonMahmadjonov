"""Плохая связь: badnet.py <порт> <порт сервера> <задержка мс> <разброс мс> <потери %> — UDP-посредник"""
import sys, socket, select, heapq, random, time
port, to, lag, jit, loss = int(sys.argv[1]), int(sys.argv[2]), *map(float, sys.argv[3:6]); S = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); S.bind(("127.0.0.1", port)); up = {}; back = {}; q = []; n = 0; lost = 0; end = time.time() + 100
while time.time() < end:
    r, _, _ = select.select([S, *back], [], [], max(0, min(.01, q[0][0] - time.time())) if q else .01)
    for s in r:
        try: d, a = s.recvfrom(65535)
        except OSError: continue
        n += 1
        if s is S:
            if a not in up: u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.bind(("127.0.0.1", 0)); up[a] = u; back[u] = a
            out, dst = up[a], ("127.0.0.1", to)
        else: out, dst = S, back[s]
        if random.random() * 100 < loss: lost += 1; continue
        heapq.heappush(q, (time.time() + max(0, random.gauss(lag, jit)) / 1000, n, d, out, dst))
    while q and q[0][0] <= time.time(): _, _, d, out, dst = heapq.heappop(q); out.sendto(d, dst)
