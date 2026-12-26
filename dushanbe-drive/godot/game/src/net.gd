class_name Net extends Node
## Сеть. Один и тот же код — сервер на компьютере, игра на телефоне по Wi-Fi и клиент.
## Каждый считает движение своего человека и своей машины, сервер проверяет скорость и границы и раздаёт всем.
const PORT := 7788
const VERSION := 1
const PLAYERS := 32
const TICK := 0.05
const HEAR := 32.0 ## дальше этого голос не передаётся
const ST_AIR := 1
const ST_SIT := 2
const ST_TALK := 4
const CAR_LIGHT := 1
const CAR_BRAKE := 2
const CAR_HORN := 4
const BOT_ID := 100 ## боты 100…199; номера живых игроков движок выбирает случайно до 2^31
static func bot(id: int) -> bool: return id >= BOT_ID and id < BOT_ID + 100

signal joined_game()
signal failed(why: String)
signal left(why: String)
signal player_in(id: int)
signal player_out(id: int)
signal seated(id: int, car: int, seat: int, at: Vector3)
signal greet_asked(from: int)
signal greet_started(a: int, b: int, mid: Vector3, yaw: float)
signal waved(id: int)
signal voice_in(id: int, data: PackedByteArray)
signal moved_back(at: Vector3)
signal note(text: String)
signal progress(text: String)

var players := {} ## id → {name, look, pos, yaw, v, st, car, seat, buf}
var cars: Array[Dictionary] = []
var me := 0
var my_name := "Гость"
var my_look := "m1"
var dedicated := false
var running := false
var game_name := ""
var bots := 0
var stat := {in_bytes = 0, out_bytes = 0, ticks = 0}
var _clock := 0.0
var _offset := INF ## местные часы − часы сервера
var _acc := 0.0
var _greets := {}
var _full := 0
var _answer: PacketPeerUDP
var _tunnel: Node ## запасная дорога по TCP
var _try := {} ## куда сейчас подключаемся: address, port, till
var by_tcp := false
var udp_off := false ## для проверки: сразу по TCP
var _bots: Array[Dictionary] = []

func now() -> float: return Time.get_ticks_usec() / 1e6
func is_host() -> bool: return running and multiplayer.is_server()

func fresh_cars() -> void:
	cars.clear(); var r := RandomNumberGenerator.new(); r.seed = 11
	var paints := [Color("ece6d3"), Color("8f1d1d"), Color("20262c"), Color("d9dcde"), Color("24406b"), Color("5c6670"), Color("2f4a38"), Color("b9b2a0")]
	for c in World.data.cars:
		var q := Basis(Vector3(1, World.data.slope[0], 0).normalized(), Vector3(-World.data.slope[0], 1, -World.data.slope[1]).normalized(), Vector3(0, World.data.slope[1], 1).normalized()).orthonormalized() * Basis(Vector3.UP, c[2])
		cars.append({kind = c[3], paint = paints[r.randi() % paints.size()], plate = "%04d %s 01" % [r.randi_range(100, 9999), ["AA", "AB", "TA", "BB"][r.randi() % 4]], pos = Vector3(c[0], World.ground_at(c[0], c[1]) + 0.02, c[1]), rot = q.get_rotation_quaternion(), vel = Vector3.ZERO, steer = 0.0, flags = 0, seats = [0, 0, 0, 0], buf = [], t = -9.0, seen = 0.0})

# ---------- начало и конец ----------
func host(alone_server: bool, port := PORT) -> String:
	var p := ENetMultiplayerPeer.new(); var e := p.create_server(port, PLAYERS)
	if e != OK: return "Не удалось открыть порт %d (ошибка %d)" % [port, e]
	p.host.compress(ENetConnection.COMPRESS_NONE); multiplayer.multiplayer_peer = p; dedicated = alone_server; running = true; fresh_cars(); _wire()
	_answer = PacketPeerUDP.new()
	if _answer.bind(port + 1) != OK: push_warning("поиск по Wi-Fi недоступен: занят порт %d" % (port + 1)); _answer = null
	if dedicated:
		var t := _pipe().serve(port) as Error
		if t != OK: push_warning("запасная дорога TCP %d недоступна (ошибка %d)" % [port, t])
	if not dedicated: me = 1; _enter(1, my_name, my_look); joined_game.emit()
	for i in bots: _bot(i)
	return ""

func _pipe() -> Node:
	if not _tunnel:
		_tunnel = preload("res://src/tunnel.gd").new(); add_child(_tunnel)
		_tunnel.ready_to_use.connect(func(local: int): if _try: _connect("127.0.0.1", local))
		_tunnel.broken.connect(_no_answer)
	return _tunnel

## сначала напрямую по UDP; если за 5 секунд ответа нет — те же пакеты через TCP
func join(address: String, port := PORT) -> String:
	stop(); _try = {address = address, port = port, till = now() + 5.0}
	if udp_off: _detour(); return ""
	var e := _connect(address, port)
	if e: _try = {}
	return e
func _connect(address: String, port: int) -> String:
	var p := ENetMultiplayerPeer.new(); var e := p.create_client(address, port)
	if e != OK: return "Неверный адрес (ошибка %d)" % e
	multiplayer.multiplayer_peer = p; dedicated = false; running = true; fresh_cars(); _wire(); return ""
func _detour() -> void:
	by_tcp = true; _try.till = INF; _drop(); progress.emit("Прямая связь не проходит, пробуем запасную…"); _pipe().dial(_try.address, _try.port)
func _no_answer() -> void:
	if _try and not by_tcp: _detour(); return
	stop(); failed.emit("Сервер не отвечает. Проверьте адрес, интернет и что сервер запущен.")
func _drop() -> void:
	if multiplayer.multiplayer_peer: multiplayer.multiplayer_peer.close(); multiplayer.multiplayer_peer = OfflineMultiplayerPeer.new()
func _process(_dt: float) -> void:
	if _try and now() > _try.till: _detour()

var _wired := false
func _wire() -> void:
	if _wired: return
	_wired = true
	multiplayer.connected_to_server.connect(func(): _try = {}; me = multiplayer.get_unique_id(); hello.rpc_id(1, VERSION, my_name, my_look))
	multiplayer.connection_failed.connect(_no_answer)
	multiplayer.server_disconnected.connect(func(): stop(); left.emit("Связь с сервером потеряна."))
	multiplayer.peer_disconnected.connect(func(id: int): if multiplayer.is_server(): _gone(id))

func stop() -> void:
	running = false; players.clear(); _bots.clear(); _greets.clear(); _offset = INF; me = 0; _try = {}; by_tcp = false
	if _answer: _answer.close(); _answer = null
	_drop()
	if _tunnel and not dedicated: _tunnel.close()

# ---------- разговор клиента с сервером ----------
func ask(what: String, args := []) -> void:
	if not running: return
	if multiplayer.is_server(): _request(me, what, args)
	else: request.rpc_id(1, what, args)
@rpc("any_peer", "call_remote", "reliable") func request(what: String, args: Array) -> void: if multiplayer.is_server(): _request(multiplayer.get_remote_sender_id(), what, args)
func tell(id: int, what: String, args := []) -> void:
	if bot(id): return
	if id == me: _event(what, args)
	elif id in multiplayer.get_peers(): event.rpc_id(id, what, args)
func tell_all(what: String, args := [], except := 0) -> void:
	for id in players: if id != except: tell(id, what, args)
@rpc("authority", "call_remote", "reliable") func event(what: String, args: Array) -> void: _event(what, args)

func _event(what: String, a: Array) -> void:
	match what:
		"welcome": joined_game.emit()
		"in":
			if not is_host(): players[a[0]] = _new(a[1], a[2], a[3])
			player_in.emit(a[0])
		"out":
			player_out.emit(a[0])
			if not is_host(): players.erase(a[0])
		"seat":
			if not is_host(): _sit(a[0], a[1], a[2])
			seated.emit(a[0], a[1], a[2], a[3])
		"greet_ask": greet_asked.emit(a[0])
		"greet_go": greet_started.emit(a[0], a[1], a[2], a[3])
		"wave": waved.emit(a[0])
		"back": moved_back.emit(a[0])
		"note": note.emit(a[0])
		"bye": var why: String = a[0]; stop(); failed.emit(why)

@rpc("any_peer", "call_remote", "reliable") func hello(version: int, nick: String, look: String) -> void:
	if not multiplayer.is_server(): return
	var id := multiplayer.get_remote_sender_id()
	if id in players: return
	if version != VERSION: event.rpc_id(id, "bye", ["Версия игры не совпадает с сервером: обновите игру."]); return
	if players.size() - _bots.size() >= PLAYERS: event.rpc_id(id, "bye", ["На сервере нет мест."]); return
	for q in players: var p: Dictionary = players[q]; event.rpc_id(id, "in", [q, p.name, p.look, p.pos]); if p.car >= 0: event.rpc_id(id, "seat", [q, p.car, p.seat, p.pos])
	_enter(id, nick, look); _full = 0; event.rpc_id(id, "welcome", [])

# ---------- сервер ----------
func _new(nick: String, look: String, at: Vector3) -> Dictionary: return {name = nick, look = look if look in Person.LOOKS else "m1", pos = at, yaw = 0.0, v = 0.0, st = 0, car = -1, seat = 0, buf = [], t = now(), busy = 0.0, voice = 0.0, bad = 0}
func clean(nick: String) -> String:
	var s := ""
	for c in nick.strip_edges().left(16): if c.unicode_at(0) >= 32 and not c in "[]<>": s += c
	return s if s.length() >= 2 else "Гость"
func _enter(id: int, nick: String, look: String) -> void:
	var n := clean(nick); var k := 2
	while players.values().any(func(p): return p.name == n): n = "%s %d" % [clean(nick), k]; k += 1
	players[id] = _new(n, look, spawn()); tell_all("in", [id, n, players[id].look, players[id].pos]); print("вошёл ", n, ", игроков ", players.size() - _bots.size())
func spawn() -> Vector3:
	var s: Array = World.data.spawn; var x: float = s[0] + randf_range(-1.0, 1.0); var z: float = s[1] + randf_range(-5, 5); return Vector3(x, World.ground_at(x, z) + 0.2, z)
func _gone(id: int) -> void:
	if not id in players: return
	var p: Dictionary = players[id]
	if p.car >= 0: cars[p.car].seats[p.seat] = 0
	print("вышел ", p.name); players.erase(id); _greets.erase(id); tell_all("out", [id])

func _sit(id: int, car: int, seat: int) -> void:
	var p: Dictionary = players.get(id, {})
	if p.is_empty(): return
	if p.car >= 0: cars[p.car].seats[p.seat] = 0
	p.car = car; p.seat = seat; p.buf.clear()
	if car >= 0: cars[car].seats[seat] = id; cars[car].buf.clear()

func _request(id: int, what: String, a: Array) -> void:
	if not id in players: return
	var p: Dictionary = players[id]
	match what:
		"enter":
			if a.size() < 1 or typeof(a[0]) != TYPE_INT or a[0] < 0 or a[0] >= cars.size() or p.car >= 0: return
			var c := cars[a[0]]; var seat: int = c.seats.find(0)
			if seat < 0: tell(id, "note", ["В машине нет мест"]); return
			if p.pos.distance_to(c.pos) > 5.0 or c.vel.length() > 2.0: return
			_sit(id, a[0], seat); tell_all("seat", [id, a[0], seat, p.pos])
		"exit":
			if p.car < 0: return
			var c := cars[p.car]
			if c.vel.length() > 4.0: tell(id, "note", ["Сначала остановитесь"]); return
			var side := -1.0 if p.seat % 2 == 0 else 1.0; var at: Vector3 = c.pos + Basis(c.rot) * Vector3(side * 1.55, 0.25, 0.75 if p.seat > 1 else -0.1); p.pos = at; p.st = 0; _sit(id, -1, 0); tell_all("seat", [id, -1, 0, at])
		"wave": if now() > p.busy: p.busy = now() + 2.0; tell_all("wave", [id])
		"greet":
			if a.size() < 1 or not a[0] in players or a[0] == id: return
			var o: Dictionary = players[a[0]]
			if p.car >= 0 or o.car >= 0 or p.pos.distance_to(o.pos) > 4.0 or now() < p.busy or now() < o.busy: return
			if _greets.has(id) and _greets[id][0] == a[0] and now() < _greets[id][1]: _shake(a[0], id); return
			if bot(a[0]): _shake(id, a[0]); return
			_greets[a[0]] = [id, now() + 10.0]; tell(a[0], "greet_ask", [id])
		"greet_yes": if _greets.has(id) and now() < _greets[id][1] and _greets[id][0] in players and players[_greets[id][0]].pos.distance_to(p.pos) < 5.0: _shake(_greets[id][0], id)
func _shake(a: int, b: int) -> void:
	_greets.erase(a); _greets.erase(b); var p: Vector3 = players[a].pos; var q: Vector3 = players[b].pos; var d := q - p; var mid := (p + q) / 2
	players[a].busy = now() + 5.0; players[b].busy = now() + 5.0; tell_all("greet_go", [a, b, mid, atan2(-d.x, -d.z)])

## движение игрока: проверка на сервере
@rpc("any_peer", "call_remote", "unreliable_ordered", 1) func motion(b: PackedByteArray) -> void:
	if not multiplayer.is_server(): return
	var id := multiplayer.get_remote_sender_id()
	if id in players and b.size() >= 17: stat.in_bytes += b.size(); _motion(id, b)
func _motion(id: int, b: PackedByteArray) -> void:
	var p: Dictionary = players[id]; var t := now(); var dt := clampf(t - p.t, 0.0, 1.0); var pos := Vector3(b.decode_float(0), b.decode_float(4), b.decode_float(8))
	if not pos.is_finite(): return
	p.yaw = b.decode_u16(12) / 65535.0 * TAU; p.v = b.decode_u8(14) / 10.0; p.st = b.decode_u8(15)
	if p.car >= 0:
		if p.seat == 0 and b.size() >= 47:
			var c := cars[p.car]; var cp := Vector3(b.decode_float(17), b.decode_float(21), b.decode_float(25))
			if cp.is_finite() and cp.distance_to(c.pos) < 62.0 * dt + 3.0 and _inside(cp, 6.0): c.pos = cp; c.rot = _q(b, 29); c.vel = Vector3(b.decode_s16(37), b.decode_s16(39), b.decode_s16(41)) / 100.0; c.steer = b.decode_s8(43) / 127.0; c.flags = b.decode_u8(44); c.t = t; p.pos = c.pos; p.t = t
			elif id != 1: p.bad += 1; tell(id, "back", [c.pos])
		else: p.pos = cars[p.car].pos; p.t = t
		return
	var flat := Vector2(pos.x - p.pos.x, pos.z - p.pos.z).length()
	if (flat < 6.2 * dt + 0.9 or t < p.busy) and absf(pos.y - p.pos.y) < 14.0 * dt + 1.5 and _inside(pos, 1.0): p.pos = pos; p.t = t
	else: p.bad += 1; if t - p.get("told", 0.0) > 0.3: p.told = t; tell(id, "back", [p.pos])
func _inside(p: Vector3, m: float) -> bool: var b: Array = World.data.bounds; return p.x > b[0] - m and p.x < b[2] + m and p.z > b[1] - m and p.z < b[3] + m and absf(p.y - World.ground_at(p.x, p.z)) < 40.0

static func _q(b: PackedByteArray, o: int) -> Quaternion: var q := Quaternion(b.decode_s16(o), b.decode_s16(o + 2), b.decode_s16(o + 4), b.decode_s16(o + 6)); return q.normalized() if q.length_squared() > 1.0 else Quaternion.IDENTITY
static func _pq(b: PackedByteArray, o: int, q: Quaternion) -> void: b.encode_s16(o, int(q.x * 32000)); b.encode_s16(o + 2, int(q.y * 32000)); b.encode_s16(o + 4, int(q.z * 32000)); b.encode_s16(o + 6, int(q.w * 32000))
static func _p3(b: PackedByteArray, o: int, v: Vector3) -> void: b.encode_float(o, v.x); b.encode_float(o + 4, v.y); b.encode_float(o + 8, v.z)
static func _v3(b: PackedByteArray, o: int, v: Vector3) -> void: for i in 3: b.encode_s16(o + i * 2, clampi(int(v[i] * 100), -32000, 32000))

## своё движение → серверу; car = {} если пешком
func send_me(pos: Vector3, yaw: float, v: float, st: int, car := {}) -> void:
	if not running or not me in players: return
	var b := PackedByteArray(); b.resize(47 if car else 17); _p3(b, 0, pos); b.encode_u16(12, int(fposmod(yaw, TAU) / TAU * 65535)); b.encode_u8(14, clampi(int(v * 10), 0, 255)); b.encode_u8(15, st); b.encode_u8(16, 0)
	if car: _p3(b, 17, car.pos); _pq(b, 29, car.rot); _v3(b, 37, car.vel); b.encode_s8(43, int(car.steer * 127)); b.encode_u8(44, car.flags)
	if multiplayer.is_server(): _motion(me, b)
	else: motion.rpc_id(1, b); stat.out_bytes += b.size()

func _physics_process(dt: float) -> void:
	if not running or not multiplayer.is_server(): return
	_acc += dt; _step_bots(dt)
	if _answer:
		while _answer.get_available_packet_count() > 0:
			var q := _answer.get_packet(); var ip := _answer.get_packet_ip(); var port := _answer.get_packet_port()
			if q.get_string_from_utf8() == "DUSHANBE?": _answer.set_dest_address(ip, port); _answer.put_packet(JSON.stringify({game = "dushanbe", name = game_name if game_name else my_name, players = players.size() - _bots.size(), max = PLAYERS, v = VERSION, port = PORT}).to_utf8_buffer())
	if _acc < TICK: return
	_acc = fmod(_acc, TICK); _snapshot()

func _snapshot() -> void:
	stat.ticks += 1; _full += 1; var t := now(); var go: Array[int] = []
	for i in cars.size(): if t - cars[i].t < 1.5 or (_full + i) % 40 == 0 or _full < 4: go.append(i)
	var ids := players.keys(); var part := 0; var cp := 0
	while part < ids.size() or cp < go.size(): # пакет не больше ~1200 байт, чтобы сеть не резала его на куски
		var np := mini(ids.size() - part, 50); var nc := mini(go.size() - cp, (1190 - np * 22) / 29); var b := PackedByteArray(); b.resize(10 + np * 22 + nc * 29); b.encode_double(0, t); b.encode_u8(8, np); var o := 9
		for k in np:
			var id: int = ids[part + k]; var p: Dictionary = players[id]; b.encode_u32(o, id); _p3(b, o + 4, p.pos); b.encode_u16(o + 16, int(fposmod(p.yaw, TAU) / TAU * 65535)); b.encode_u8(o + 18, clampi(int(p.v * 10), 0, 255)); b.encode_u8(o + 19, p.st); b.encode_s8(o + 20, p.car); b.encode_u8(o + 21, p.seat); o += 22
		b.encode_u8(o, nc); o += 1
		for k in nc:
			var c := cars[go[cp + k]]; b.encode_u8(o, go[cp + k]); _p3(b, o + 1, c.pos); _pq(b, o + 13, c.rot); _v3(b, o + 21, c.vel); b.encode_s8(o + 27, int(c.steer * 127)); b.encode_u8(o + 28, c.flags); o += 29
		part += np; cp += nc
		for id in multiplayer.get_peers(): if id in players: snap.rpc_id(id, b); stat.out_bytes += b.size()
		if not dedicated: _snap(b)

@rpc("authority", "call_remote", "unreliable_ordered", 1) func snap(b: PackedByteArray) -> void: stat.in_bytes += b.size(); _snap(b)
func _snap(b: PackedByteArray) -> void:
	var t := b.decode_double(0); var off := now() - t; _offset = off if _offset == INF or absf(off - _offset) > 0.5 else (off if off < _offset else lerpf(_offset, off, 0.01)); var o := 9
	for k in b.decode_u8(8):
		var id := b.decode_u32(o)
		if id in players and id != me:
			var p: Dictionary = players[id]; p.buf.append([t, Vector3(b.decode_float(o + 4), b.decode_float(o + 8), b.decode_float(o + 12)), b.decode_u16(o + 16) / 65535.0 * TAU, b.decode_u8(o + 18) / 10.0, b.decode_u8(o + 19)])
			if p.buf.size() > 24: p.buf.pop_front()
		o += 22
	var n := b.decode_u8(o); o += 1
	for k in n:
		var c := cars[b.decode_u8(o)]; c.buf.append([t, Vector3(b.decode_float(o + 1), b.decode_float(o + 5), b.decode_float(o + 9)), _q(b, o + 13), Vector3(b.decode_s16(o + 21), b.decode_s16(o + 23), b.decode_s16(o + 25)) / 100.0, b.decode_s8(o + 27) / 127.0, b.decode_u8(o + 28)]); c.seen = now()
		if c.buf.size() > 24: c.buf.pop_front()
		o += 29

## где показывать чужого игрока или машину сейчас (с запасом 0,1 с, чтобы сглаживать задержки)
func view(buf: Array, delay := 0.1) -> Array:
	if buf.is_empty(): return []
	var t := now() - _offset - delay
	while buf.size() > 2 and buf[1][0] <= t: buf.pop_front()
	var a: Array = buf[0]
	if buf.size() == 1 or t <= a[0]: return a
	var b: Array = buf[1]; var k: float = (t - a[0]) / maxf(b[0] - a[0], 0.001); var r := b.duplicate()
	if k <= 1.0:
		r[1] = a[1].lerp(b[1], k); r[2] = a[2].slerp(b[2], k) if a[2] is Quaternion else lerp_angle(a[2], b[2], k); r[3] = lerp(a[3], b[3], k)
	else: # пакет опоздал: немного продолжаем движение, потом останавливаемся
		var ex := minf(t - b[0], 0.25); r[1] = b[1] + (b[3] * ex if b[3] is Vector3 else (b[1] - a[1]) / maxf(b[0] - a[0], 0.001) * ex)
	return r

# ---------- голос ----------
func send_voice(data: PackedByteArray) -> void:
	if not running or not me in players: return
	if multiplayer.is_server(): _voice(me, data)
	else: voice.rpc_id(1, data); stat.out_bytes += data.size()
@rpc("any_peer", "call_remote", "unreliable_ordered", 2) func voice(data: PackedByteArray) -> void:
	if multiplayer.is_server() and multiplayer.get_remote_sender_id() in players: _voice(multiplayer.get_remote_sender_id(), data)
func _voice(id: int, data: PackedByteArray) -> void:
	var p: Dictionary = players[id]; var t := now(); p.voice = maxf(p.voice, t - 0.5) + 0.034 # не больше ~30 пакетов в секунду
	if data.size() > 700 or p.voice > t + 0.5: return
	for q in players:
		if q == id or bot(q): continue
		var o: Dictionary = players[q]
		if o.pos.distance_to(p.pos) > HEAR and (p.car < 0 or p.car != o.car): continue
		if q == me: voice_in.emit(id, data)
		else: heard.rpc_id(q, id, data); stat.out_bytes += data.size()
@rpc("authority", "call_remote", "unreliable_ordered", 2) func heard(id: int, data: PackedByteArray) -> void: stat.in_bytes += data.size(); voice_in.emit(id, data)

# ---------- прохожие ----------
func _bot(i: int) -> void:
	var names := ["Фаррух", "Манижа", "Рустам", "Нигина", "Далер", "Ситора", "Бахром", "Зарина"]; var looks := ["m2", "f1", "m4", "f2", "m3", "f1", "m1", "f2"]; var w: Array = World.data.walks; var id := BOT_ID + i; var k := (i * 7) % w.size(); var a: Array = w[k][0]
	players[id] = _new(names[i % 8] + " (бот)", looks[i % 8], Vector3(a[0], World.ground_at(a[0], a[1]) + 0.15, a[1])); _bots.append({id = id, way = k, at = 0, dir = 1, wait = 0.0}); tell_all("in", [id, players[id].name, players[id].look, players[id].pos])
func _step_bots(dt: float) -> void:
	for b in _bots:
		var p: Dictionary = players[b.id]; var w: Array = World.data.walks[b.way]; p.t = now()
		if now() < p.busy or b.wait > 0: b.wait -= dt; p.v = 0.0; continue
		if b.at + b.dir < 0 or b.at + b.dir >= w.size():
			b.dir = -b.dir; b.wait = randf_range(1, 6); var here := Vector2(p.pos.x, p.pos.z)
			for k in World.data.walks.size():
				var o: Array = World.data.walks[k]
				if k != b.way and randf() < 0.5:
					if here.distance_to(Vector2(o[0][0], o[0][1])) < 4: b.way = k; b.at = 0; b.dir = 1; break
					if here.distance_to(Vector2(o[-1][0], o[-1][1])) < 4: b.way = k; b.at = o.size() - 1; b.dir = -1; break
			continue
		var g: Array = w[b.at + b.dir]; var d := Vector3(g[0] - p.pos.x, 0, g[1] - p.pos.z); var step := 1.3 * dt
		if d.length() < step * 1.5: b.at += b.dir; continue
		d = d.normalized(); p.pos += d * step; p.pos.y = World.ground_at(p.pos.x, p.pos.z) + 0.15; p.v = 1.3; p.yaw = lerp_angle(p.yaw, atan2(-d.x, -d.z), minf(1, dt * 5)); p.st = 0
