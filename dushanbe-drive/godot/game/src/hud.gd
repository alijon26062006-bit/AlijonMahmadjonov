class_name Hud extends Control
## Кнопки и приборы. Касания разбираются сами: каждый палец держит свою кнопку, джойстик или камеру.
signal menu_wanted
var game: Game
var player: Player
var driving := false
var sitting := false
var keys := {} ## имя → {at, r, icon, on}
var fingers := {} ## палец → имя кнопки, "stick" или "look"
var stick := Vector2.ZERO
var knob := Vector2.ZERO
var act := "" ## что делает большая кнопка: car, greet, exit
var target := 0
var asked := {}
var msg := ""
var msg_t := 0.0
var icons := {}
var run_lock := false
var fps := 60.0
var show_fps := true
var pinch := {}

func _ready() -> void:
	set_anchors_and_offsets_preset(PRESET_FULL_RECT); mouse_filter = MOUSE_FILTER_IGNORE; theme = Style.theme()
	for f in ["run", "jump", "car", "hand", "wave", "mic", "micoff", "menu", "left", "right", "gas", "brake", "handbrake", "horn", "light", "exit", "eye"]: icons[f] = load("res://ui/%s.svg" % f)
	game.net.greet_asked.connect(func(id): if id in game.net.players and not game.voice.muted.get(id, false): asked = {id = id, t = 10.0}); game.net.note.connect(say); resized.connect(place); mode(false, false)

func say(t: String) -> void: msg = t; msg_t = 3.5
func mode(sit: bool, drive: bool) -> void:
	sitting = sit; driving = drive; 
	fingers.clear(); stick = Vector2.ZERO; knob = Vector2.ZERO; asked = {}
	if player: player.move = Vector2.ZERO; player.inside = false
	place()
func safe() -> Vector4: ## вырез экрана: слева, сверху, справа, снизу
	var w := Vector2(DisplayServer.window_get_size()); var s := DisplayServer.get_display_safe_area(); if OS.get_name() != "Android" or w.x < 1: return Vector4(24, 0, 24, 0)
	var k := size.x / w.x; return Vector4(maxf(24, s.position.x * k), s.position.y * k, maxf(24, (w.x - s.end.x) * k), maxf(0, (w.y - s.end.y) * k))
func place() -> void:
	keys.clear(); var e := safe(); var W := size.x - e.z; var H := size.y - e.w; var add := func(n: String, at: Vector2, r: float, icon := ""): keys[n] = {at = at, r = r, icon = icon if icon else n}
	add.call("menu", Vector2(W - 60, 66), 42); add.call("mic", Vector2(W - 172, 66), 46)
	if sitting:
		add.call("exit", Vector2(W - 86, H * 0.42), 54); add.call("eye", Vector2(W - 284, 66), 42)
		if driving: add.call("left", Vector2(e.x + 128, H - 170), 100); add.call("right", Vector2(e.x + 352, H - 170), 100); add.call("gas", Vector2(W - 126, H - 196), 104); add.call("brake", Vector2(W - 352, H - 152), 86); add.call("handbrake", Vector2(W - 520, H - 110), 56); add.call("horn", Vector2(W - 222, H * 0.42 + 40), 52); add.call("light", Vector2(e.x + 72, H - 356), 46)
	else: add.call("run", Vector2(W - 120, H - 330), 62); add.call("jump", Vector2(W - 130, H - 146), 82); add.call("act", Vector2(W - 330, H - 190), 78, "hand"); add.call("wave", Vector2(W - 290, H - 356), 52)
	queue_redraw()

func _at(p: Vector2) -> String:
	for n in keys: if keys[n].at.distance_to(p) < keys[n].r * 1.2 and (n != "act" or act): return n
	return ""
func _input(e: InputEvent) -> void:
	if not visible or not player: return
	if e is InputEventScreenTouch:
		if e.pressed:
			if asked and _ask_rect(0).has_point(e.position): game.net.ask("greet_yes"); asked = {}; return
			if asked and _ask_rect(1).has_point(e.position): asked = {}; return
			var n := _at(e.position)
			if n: fingers[e.index] = n; _press(n)
			elif not sitting and e.position.x < size.x * 0.4 and e.position.y > size.y * 0.3 and not "stick" in fingers.values(): fingers[e.index] = "stick"; stick = e.position; knob = Vector2.ZERO
			else: fingers[e.index] = "look"
		else:
			var n: String = fingers.get(e.index, ""); fingers.erase(e.index)
			if n == "stick": stick = Vector2.ZERO; knob = Vector2.ZERO
			pinch.erase(e.index)
	elif e is InputEventScreenDrag:
		var n: String = fingers.get(e.index, "")
		if n == "stick": knob = (e.position - stick).limit_length(120)
		elif n == "look":
			var looks := fingers.keys().filter(func(k): return fingers[k] == "look")
			if looks.size() == 2: # два пальца — ближе и дальше
				pinch[e.index] = e.position
				if pinch.size() == 2: var v := pinch.values(); var d: float = v[0].distance_to(v[1]); var o := looks.filter(func(k): return k != e.index); if player.has_meta("pinch"): player.dist = clampf(player.dist * (player.get_meta("pinch") / maxf(d, 1)), 1.2, 7.0); player.set_meta("pinch", d); o.clear()
			else: pinch.clear(); player.remove_meta("pinch"); player.look(e.relative, 0.0042)
		elif n == "left" or n == "right": # палец скользит с одной стрелки на другую
			var m := _at(e.position); if m == "left" or m == "right": fingers[e.index] = m

func _press(n: String) -> void:
	if OS.get_name() == "Android": Input.vibrate_handheld(12)
	match n:
		"jump": player.want_jump = true
		"run": run_lock = not run_lock
		"wave": game.net.ask("wave")
		"act": do_act()
		"exit": game.net.ask("exit")
		"mic": var on := game.voice.toggle(not game.voice.on); say(game.voice.problem if game.voice.problem else ("Микрофон включён: вас слышат те, кто рядом" if on else "Микрофон выключен"))
		"menu": menu_wanted.emit()
		"eye": player.inside = not player.inside
		"light": player.ride.lights = not player.ride.lights
func do_act() -> void:
	if act == "car": game.net.ask("enter", [target])
	elif act == "greet": game.net.ask("greet", [target]); if target < Net.BOT_ID: say("Вы протянули руку. Ждём ответа…")

func down(n: String) -> bool: return n in fingers.values()
func key(k: Key) -> float: return 1.0 if Input.is_physical_key_pressed(k) else 0.0
func _process(dt: float) -> void:
	if not visible or not player: return
	fps = lerpf(fps, 1.0 / maxf(dt, 0.001), 0.05); msg_t -= dt; if asked: asked.t -= dt; if asked.t <= 0: asked = {}
	var kb := Vector2(key(KEY_D) - key(KEY_A), key(KEY_W) - key(KEY_S))
	if driving and player.ride:
		var c := player.ride; c.turn = clampf((1.0 if down("left") else 0.0) - (1.0 if down("right") else 0.0) - kb.x, -1, 1); c.gas = maxf(1.0 if down("gas") else 0.0, maxf(kb.y, 0)); c.brake_ = maxf(1.0 if down("brake") else 0.0, maxf(-kb.y, 0)); c.hand = down("handbrake") or Input.is_physical_key_pressed(KEY_SPACE); c.horn = down("horn") or Input.is_physical_key_pressed(KEY_H)
	elif not sitting:
		player.move = Vector2(knob.x, -knob.y) / 110.0 if stick != Vector2.ZERO else kb; player.run = run_lock and player.move.length() > 0.5 or knob.length() > 116 or Input.is_physical_key_pressed(KEY_SHIFT)
		if player.move.length() < 0.1: run_lock = run_lock and stick != Vector2.ZERO
		act = ""; var c := game.nearest_car(); var h := game.nearest_person()
		if h and not player.shake: act = "greet"; target = h
		if c >= 0 and (not h or game.others[h].global_position.distance_to(player.global_position) > 1.8): act = "car"; target = c
		if player.shake: act = ""
		keys.act.icon = "car" if act == "car" else "hand"
	queue_redraw()
func _unhandled_key_input(e: InputEvent) -> void:
	if not player or not e.pressed or e.echo: return
	match e.physical_keycode:
		KEY_E:
			if sitting: game.net.ask("exit")
			else: do_act()
		KEY_SPACE: player.want_jump = true
		KEY_V: _press("mic")
		KEY_G: _press("wave")
		KEY_C: player.inside = not player.inside
		KEY_L: if driving: _press("light")

func _ask_rect(i: int) -> Rect2: return Rect2(size.x / 2 - 270 + i * 300, 196, 270, 78)
func word(at: Vector2, t: String, s := 26, w := 600, c := Color.WHITE, mid := true) -> void:
	var f := Style.font(w); var x := f.get_string_size(t, HORIZONTAL_ALIGNMENT_LEFT, -1, s).x if mid else 0.0; draw_string_outline(f, at - Vector2(x / 2, 0), t, HORIZONTAL_ALIGNMENT_LEFT, -1, s, 8, Color(0, 0, 0, 0.45)); draw_string(f, at - Vector2(x / 2, 0), t, HORIZONTAL_ALIGNMENT_LEFT, -1, s, c)
func plate(r: Rect2, c: Color, rad := 18) -> void: draw_style_box(Style.box(c, rad), r)
func _draw() -> void:
	if not player: return
	for n in keys:
		if n == "act" and not act: continue
		var k: Dictionary = keys[n]; var hot: bool = down(n) or n == "run" and run_lock or n == "mic" and game.voice.on or n == "light" and player.ride and player.ride.lights; var c := Color(0.05, 0.07, 0.09, 0.42)
		if n == "act": c = Color(Style.GOLD, 0.92)
		elif hot: c = Color(1, 1, 1, 0.34)
		draw_circle(k.at, k.r, c, true, -1, true); draw_arc(k.at, k.r, 0, TAU, 48, Color(1, 1, 1, 0.42 if not hot else 0.85), 2.5, true)
		if n == "mic" and game.voice.on: draw_arc(k.at, k.r + 7, -PI / 2, -PI / 2 + TAU * clampf(game.voice.level * 7, 0.02, 1), 40, Color("5fe08a") if game.voice.talking else Color(1, 1, 1, 0.5), 5, true)
		var s: float = k.r * 1.12; draw_texture_rect(icons["micoff" if n == "mic" and not game.voice.on else k.icon], Rect2(k.at - Vector2(s, s) / 2, Vector2(s, s)), false, Color(0.12, 0.09, 0.03) if n == "act" else Color(1, 1, 1, 0.95))
	if act and not sitting: word(keys.act.at + Vector2(0, -keys.act.r - 16), "Сесть в машину" if act == "car" else "Поздороваться", 26, 700)
	if not sitting:
		var e := safe(); var c := stick if stick != Vector2.ZERO else Vector2(e.x + 220, size.y - 230); draw_circle(c, 120, Color(0.05, 0.07, 0.09, 0.28), true, -1, true); draw_arc(c, 120, 0, TAU, 64, Color(1, 1, 1, 0.3), 2.5, true); draw_circle(c + knob, 50, Color(1, 1, 1, 0.55 if stick != Vector2.ZERO else 0.3), true, -1, true)
	if player.ride: word(Vector2(size.x / 2, size.y - 60), str(player.ride.kmh()), 96, 800); word(Vector2(size.x / 2, size.y - 26), "км/ч", 26, 600, Style.SOFT); if not driving: word(Vector2(size.x / 2, size.y - 170), "Вы пассажир", 28, 600, Style.SOFT)
	var people := game.net.players.size() - game.net.players.keys().filter(func(q): return q >= Net.BOT_ID).size(); word(Vector2(size.x / 2, 44), "проспект Рудаки", 30, 700); word(Vector2(size.x / 2, 78), "Игроков: %d" % people + ("   •   %d к/с" % int(fps + 0.5) if show_fps else ""), 24, 500, Style.SOFT); _map()
	if asked: var n: String = game.net.players.get(asked.id, {}).get("name", "?"); plate(Rect2(size.x / 2 - 320, 104, 640, 192), Style.INK, 26); word(Vector2(size.x / 2, 160), n + " протягивает вам руку", 32, 700); plate(_ask_rect(0), Style.GOLD); word(_ask_rect(0).get_center() + Vector2(0, 11), "Пожать руку", 30, 700, Color(0.1, 0.08, 0.03)); plate(_ask_rect(1), Color(1, 1, 1, 0.14)); word(_ask_rect(1).get_center() + Vector2(0, 11), "Не сейчас", 30, 600)
	elif msg_t > 0: var w := Style.font(600).get_string_size(msg, HORIZONTAL_ALIGNMENT_LEFT, -1, 30).x + 70; plate(Rect2(size.x / 2 - w / 2, 110, w, 70), Style.INK, 22); word(Vector2(size.x / 2, 156), msg, 30, 600)

func _map() -> void: ## карта: дороги участка, игроки, свой взгляд
	var e := safe(); var R := 118.0; var c := Vector2(e.x + R + 6, e.y + R + 20); draw_circle(c, R, Color(0.05, 0.07, 0.09, 0.6), true, -1, true); var o := player.global_position; var turn := Transform2D(player.yaw, Vector2.ZERO); var k := 0.62; var to := func(x: float, z: float) -> Vector2: return turn * (Vector2(x - o.x, z - o.z) * k)
	for l in World.data.lanes:
		for i in l.p.size() - 1:
			var a: Vector2 = to.call(l.p[i][0], l.p[i][1]); var b: Vector2 = to.call(l.p[i + 1][0], l.p[i + 1][1]); var q := _cut(a, b, R - 3); if q: draw_line(c + q[0], c + q[1], Color(0.78, 0.8, 0.82, 0.75), maxf(3, l.w * k), true)
	for i in game.cars.size(): var g := game.cars[i].global_position; var q: Vector2 = to.call(g.x, g.z); if q.length() < R - 5: draw_circle(c + q, 3.5, Color(0.45, 0.7, 1, 0.9), true, -1, true)
	for id in game.others: var g: Vector3 = game.others[id].global_position; var q: Vector2 = (to.call(g.x, g.z) as Vector2).limit_length(R - 8); draw_circle(c + q, 6 if id < Net.BOT_ID else 4, Color("5fe08a") if id < Net.BOT_ID else Color(1, 1, 1, 0.6), true, -1, true)
	draw_colored_polygon(PackedVector2Array([c + Vector2(0, -11), c + Vector2(8, 9), c + Vector2(0, 4), c + Vector2(-8, 9)]), Style.GOLD); draw_arc(c, R, 0, TAU, 72, Color(1, 1, 1, 0.45), 3, true); var n := turn * Vector2(0, -(R - 2)); draw_circle(c + n, 14, Style.INK, true, -1, true); word(c + n + Vector2(0, 8), "С", 20, 800)
func _cut(a: Vector2, b: Vector2, r: float) -> Array:
	var d := b - a; var A := d.length_squared(); if A < 0.001: return []
	var B := a.dot(d); var C := a.length_squared() - r * r; var D := B * B - A * C; if D <= 0: return []
	var s := sqrt(D); var t0 := maxf(0, (-B - s) / A); var t1 := minf(1, (-B + s) / A); return [a + d * t0, a + d * t1] if t0 < t1 else []
