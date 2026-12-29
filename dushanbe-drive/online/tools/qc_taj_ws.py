"""Local multiplayer checks. Run python3 tools/qc_taj_ws.py [rust node] [--crowd]."""
from contextlib import ExitStack
import json
import secrets
import sys
import tempfile
import time

from qc_cls_trial import fixture, guest, launch, op, read, send, ws

HOME = [244000, 315000, 765, 0, 0, 0, 0, 0]


def emit(sock, tag, **kw):
    sock.send(json.dumps(dict(tj=tag, **kw)))


def event(sock, tag, check=None, seconds=4):
    stop = time.monotonic() + seconds
    while time.monotonic() < stop:
        raw = sock.recv(timeout=max(.01, stop - time.monotonic()))
        if not isinstance(raw, str):
            continue
        msg = json.loads(raw)
        if msg.get("tj") == tag and (not check or check(msg)):
            return msg
        if "e" in msg or msg.get("tj") == "error":
            raise AssertionError(msg)
    raise TimeoutError(tag)


def enter(sock, room="tj", req=1, ok=True, **kw):
    payload = dict(room=room, req=req, c="vaz2106", p=3, a="m1", s=HOME)
    payload.update(kw)
    emit(sock, "join", **payload)
    result = event(sock, "joined" if ok else "error")
    assert result["req"] == req and (result.get("room") == room if ok else bool(result["msg"]))
    return result


def counts(sock, wanted):
    emit(sock, "list")
    current = event(sock, "list")["counts"]
    assert {k: v for k, v in current.items() if v} == wanted, current


def expect_silence(sock, seconds):
    stop = time.monotonic() + seconds
    while time.monotonic() < stop:
        try:
            raw = sock.recv(timeout=max(.01, stop - time.monotonic()))
        except TimeoutError:
            return
        if isinstance(raw, str):
            assert "tj" not in json.loads(raw), raw


def trip(host):
    token = secrets.token_hex(20)
    with ws(host) as a, ws(host, "192.0.2.2") as b, ws(host, "192.0.2.3") as c:
        enter(a, ok=False)
        start = guest(a, token)
        guest(b)
        guest(c)
        counts(c, {})
        for bad in ["c80", "c00", "c-1", "c+1", "tj2", ""]:
            enter(a, bad, ok=False)
        for bad in [HOME[:7], [-1] + HOME[1:], [900000] + HOME[1:],
                    HOME[:1] + [600000] + HOME[2:], HOME[:2] + [11500] + HOME[3:],
                    HOME[:5] + [1.1, 0, 0], HOME[:4] + [1000, 2, 0, 0],
                    HOME[:6] + ["0", 0]]:
            enter(a, ok=False, s=bad)
        enter(a, ok=False, c="x5")
        enter(a, ok=False, c="cls63")
        profile = enter(a, req=2, id=50000, n="Another profile", a="m1.1.2.9", p=99)
        aid = profile["id"]
        assert aid != 50000 and not profile["peers"]
        other = enter(b, req=3)
        bid = other["id"]
        assert bid != aid and len(other["peers"]) == 1
        peer = other["peers"][0]
        assert peer == dict(id=aid, n=start["name"], a="m1.1.2.0",
                            c="vaz2106", p=1, s=HOME), peer
        assert event(a, "add")["peer"]["id"] == bid
        assert not enter(c, "c0", 4)["peers"]
        counts(c, {"tj": 2, "c0": 1})
        enter(a, "c1", 5, ok=False, c="x5")
        counts(c, {"tj": 2, "c0": 1})
        emit(a, "say", id=bid, n="Wrong", room="c0", text="  <Привет>!\n  ")
        chat = dict(tj="say", id=aid, n=start["name"], room="tj", text="Привет!")
        assert event(b, "say") == event(a, "say") == chat
        emit(a, "say", text="rate limited")
        for mode, speed in [(0, 22), (1, 3), (2, 115)]:
            state = [HOME[0]+mode+1, HOME[1], 880, .25, speed, mode, .1, -.2]
            emit(a, "move", s=state, id=bid, room="c0")
            frame = event(b, "frame", lambda m: m["rows"] == [[aid] + state])
            assert frame["room"] == "tj"
        emit(a, "move", s=[-1] + HOME[1:])
        assert event(b, "frame")["rows"] == [[aid] + state]
        expect_silence(c, .2)
        print("validated profiles, ownership, rooms, chat and car / foot / flight frames", flush=True)
        # No overlap with legacy driving, simulated bank balances or jobs.
        send(a, j="", c="vaz2106", rg=0)
        assert read(a, "e")["e"]
        op(a, "trial", ok=False)
        a.send(json.dumps({"s": [12, 11, 0, 0, 0, 0, 0, 0, 0, 0]}))
        counts(c, {"tj": 2, "c0": 1})
        # An authorized room switch is atomic and a retry cannot create a second player.
        switched = enter(b, "c0", 6)
        assert len(switched["peers"]) == 1 and switched["id"] == bid
        assert event(a, "drop") == dict(tj="drop", room="tj", id=bid)
        assert event(c, "add")["peer"]["id"] == bid
        assert len(enter(b, "c0", 7)["peers"]) == 1
        counts(a, {"tj": 1, "c0": 2})
        emit(b, "leave")
        assert event(c, "drop")["id"] == bid
        assert not enter(b, "c79", 8)["peers"]
        emit(b, "leave")
        send(b, j="", c="vaz2106", rg=0)
        assert read(b, "me")["me"] == bid
        enter(b, "tj", 9, ok=False)
        send(b, out=1)
        assert enter(b, "tj", 10)["peers"][0]["id"] == aid
        assert event(a, "add")["peer"]["id"] == bid
        b.close()
        assert event(a, "drop")["id"] == bid
        counts(c, {"tj": 1, "c0": 1})
        # Replacing a socket for the same account drops its avatar immediately.
        enter(c, "tj", 11)
        assert event(a, "add")["room"] == "tj"
        with ws(host) as fresh:
            after = guest(fresh, token)
            assert read(a, "kick")["kick"] == 1
            assert event(c, "drop")["id"] == aid
            counts(c, {"tj": 1})
            assert all(start[k] == after[k] for k in ("money", "km", "car", "cars", "xp"))
            current = enter(fresh, "tj", 12)
            assert current["id"] != aid and len(current["peers"]) == 1
            assert event(c, "add")["peer"]["id"] == current["id"]
            far = [600000] + HOME[1:]
            emit(fresh, "move", s=far)
            event(c, "frame", lambda m: m["rows"][0][1:] == far)
            expect_silence(c, .36)
            emit(fresh, "leave")
            assert event(c, "drop")["id"] == current["id"]
            emit(c, "leave")
            counts(c, {})
        print("validated city isolation, retry, disconnect, replacement, distant updates and cleanup", flush=True)


def crowd(host):
    # The shared map sends a compact local frame and occasionally a full roll call.
    with ws(host) as eye, ExitStack() as sockets:
        guest(eye)
        enter(eye)
        by_distance = {}
        for i in range(35, 0, -1):
            sock = sockets.enter_context(ws(host, "198.51.100." + str(i)))
            guest(sock)
            state = [HOME[0] + i * 10] + HOME[1:]
            by_distance[i] = enter(sock, s=state)["id"]
        event(eye, "add", lambda m: m["peer"]["id"] == by_distance[1])
        nearby = event(eye, "frame", lambda m: len(m["rows"]) == 32)
        assert {r[0] for r in nearby["rows"]} == {by_distance[i] for i in range(1, 33)}
        full = event(eye, "frame", lambda m: len(m["rows"]) == 35)
        assert {r[0] for r in full["rows"]} == set(by_distance.values())
        print("validated 36 players, nearest 32 snapshots and distant map markers", flush=True)


def trial(data, engine):
    key = secrets.token_hex(20)
    with launch(data, engine) as host, ws(host) as driver:
        guest(driver, key)
        assert op(driver)["car"] == "cls63"
    fixture(data, key, clsUntil=int(time.time()*1000)+3500)
    with launch(data, engine) as host, ws(host) as driver, ws(host, "192.0.2.2") as observer:
        guest(driver, key)
        guest(observer)
        enter(driver, c="cls63")
        assert enter(observer)["peers"][0]["c"] == "cls63"
        assert event(observer, "add", seconds=8)["peer"]["c"] == "vaz2106"
        assert "cls63" not in read(driver, "clsExpired")["u"]["cars"]
        enter(driver, c="cls63", ok=False)
        counts(observer, {"tj": 2})
        print("validated live trial expiration and fallback vehicle", flush=True)


if __name__ == "__main__":
    for engine in [x for x in sys.argv[1:] if x != "--crowd"] or ["rust"]:
        assert engine in {"rust", "node"}
        print(engine, flush=True)
        with tempfile.TemporaryDirectory(prefix="drive-tj-") as data:
            with launch(data, engine) as host:
                trip(host)
                if "--crowd" in sys.argv:
                    crowd(host)
            trial(data, engine)
