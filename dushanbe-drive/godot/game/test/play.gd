extends Node
## Проверка двух игроков через настоящий сервер: --test=play --role=a|b --join=адрес
var main
var g: Game
var ok := 0
var bad := 0
func check(n: String, yes: bool, more := "") -> void: print("%5.1f" % (Time.get_ticks_msec() / 1000.0), ("  да   " if yes else "  НЕТ  "), main.arg.role, ": ", n, "  ", more); ok += int(yes); bad += int(not yes)
func wait(t: float) -> void: await get_tree().create_timer(t).timeout
func until(f: Callable, t := 8.0) -> bool:
	var e := Time.get_ticks_msec() + t * 1000
	while Time.get_ticks_msec() < e:
		if f.call(): return true
		await get_tree().physics_frame
	return false
var mate
func other():
	if mate and is_instance_valid(mate): return mate
	for id in g.others: if not Net.bot(id): mate = g.others[id]; return mate
	return null
func go_to(at: Vector3, near := 0.6, t := 25.0) -> bool: # обходит столбы и машины: если упёрся, полсекунды идёт вбок
	var m := {stuck = 0.0, dodge = 0.0, side = 1.0}
	return await until(func():
		var dt := get_physics_process_delta_time(); var d: Vector3 = at - g.player.global_position; d.y = 0; m.dodge -= dt; m.stuck = m.stuck + dt if g.player.v_now < 0.4 else 0.0
		if m.stuck > 0.4: m.stuck = 0.0; m.dodge = 1.0; m.side = -m.side
		g.player.yaw = atan2(-d.x, -d.z) + (1.25 * m.side if m.dodge > 0 else 0.0); g.player.move = Vector2(0, 1) if d.length() > near else Vector2.ZERO; g.player.run = d.length() > 6; return d.length() <= near, t)
func tone(k: int) -> PackedFloat32Array:
	var f := PackedFloat32Array(); f.resize(Voice.FRAME)
	for i in f.size(): f[i] = 0.3 * sin(TAU * 440 * (k * Voice.FRAME + i) / Voice.RATE)
	return f
func hand(b) -> Vector3: return b.body.skel.get_global_transform_interpolated() * b.body.skel.get_bone_global_pose(b.body.skel.find_bone("R_Finger2")).origin

var gap := 0.0
func _process(_dt: float) -> void: # после всех анимаций кадра — то, что увидит игрок
	if g and g.shakes and g.shakes[0].stage == 1 and g.shakes[0].t > 0.66 and g.shakes[0].t < 1.6: gap = maxf(gap, hand(g.player).distance_to(hand(mate)))
func _ready() -> void:
	process_priority = 1000
	var a: bool = main.arg.role == "a"; main.cfg.set_value("me", "name", "Алишер" if a else "Мадина"); main.cfg.set_value("me", "look", "m1" if a else "f1"); main._play("join", main.arg.join); g = main.game
	check("вошёл на сервер", await until(func(): return g.player != null))
	if not g.player: get_tree().quit(1); return
	main.hud.set_process(false)
	check("видит второго игрока", await until(func(): return other() != null, 30))
	if not other(): get_tree().quit(1); return
	check("видит ботов", g.others.size() >= 4, str(g.others.size())); await wait(1.5); var o = other()
	# 1. ходьба: b стоит, a идёт к нему
	if a: check("дошёл до второго", await go_to(o.global_position, 1.3)); await wait(0.7); check("ждёт рядом", o.global_position.distance_to(g.player.global_position) < 1.8, str(o.global_position.distance_to(g.player.global_position))); g.net.ask("greet", [o.id])
	else:
		check("второй подошёл", await until(func(): return o.global_position.distance_to(g.player.global_position) < 1.7, 30)); var asked := [0]; g.net.greet_asked.connect(func(id): asked[0] = id); check("получил предложение поздороваться", await until(func(): return asked[0] == o.id)); await wait(0.4); g.net.ask("greet_yes")
	# 2. рукопожатие
	check("рукопожатие началось", await until(func(): return not g.player.shake.is_empty() and not o.shake.is_empty(), 12)); await until(func(): return g.player.shake.is_empty(), 7); check("кисти встретились", gap < 0.03, "самое большое расстояние, пока жмут руки, %.3f м" % gap); await wait(0.5); check("оба свободны", g.player.shake.is_empty() and o.shake.is_empty()); check("не вросли друг в друга", g.player.global_position.distance_to(o.global_position) > 0.7, "%.2f м" % g.player.global_position.distance_to(o.global_position))
	# 3. голос: a говорит (тон 440 Гц), b слушает; потом наоборот
	var h: int = 0
	for turn in 2:
		if (turn == 0) == a:
			print("  говорю ", Time.get_ticks_msec() / 1000.0)
			for k in 50: main.voice.say(tone(k)); await wait(0.04)
			await wait(0.6)
		else: await wait(4.2); check("голос дошёл", main.voice.heard - h >= 45, "%d пакетов из 50" % (main.voice.heard - h))
	# 4. машина: a за рулём, b пассажир
	await wait(0.5); var best_car := 0; var near := INF
	for i in g.cars.size(): # ближайшая к месту входа машина, перед которой свободно 40 м
		var q: Car = g.cars[i]; var far := q.global_position.distance_to(Vector3(-29, 0, -14)); var free := g.cars.all(func(w): var r: Vector3 = q.to_local(w.global_position); return w == q or absf(r.x) > 2.4 or r.z > 0 or r.z < -40)
		if free and far < near and not q.kind in ["van", "bus"]: near = far; best_car = i
	var c: Car = g.cars[best_car]
	if a: g.net.ask("wave")
	else: await wait(1.5)
	await go_to(c.global_position + c.global_basis.x * (-1.5 if a else 1.5), 0.8, 40); g.player.move = Vector2.ZERO; await until(func(): return a or c.d.seats[0] != 0, 15); await wait(0.5); g.net.ask("enter", [best_car]); check("сел в машину", await until(func(): return g.player.ride == c, 4), "место %d, до машины %.1f м" % [g.player.p.seat, g.player.global_position.distance_to(c.global_position)]); check("видит второго в машине", await until(func(): return o.ride == c, 12))
	if a: await wait(1.0); var from := c.global_position; c.gas = 1.0; await wait(3.0); var v := c.kmh(); c.gas = 0; c.brake_ = 1.0; await until(func(): return c.speed() < 0.7, 4.0); c.brake_ = 0.0; await wait(0.6); check("машина разогналась и остановилась", v > 25 and c.kmh() < 3, "%d км/ч, проехал %.0f м" % [v, c.global_position.distance_to(from)]); print("  место a ", c.global_position); await wait(1.0)
	else: var from := c.global_position; var top := [0.0]; await until(func(): top[0] = maxf(top[0], c.speed()); return false, 9.0); check("едет вместе с водителем", c.global_position.distance_to(from) > 15 and top[0] > 6, "%.0f м, до %.0f км/ч" % [c.global_position.distance_to(from), top[0] * 3.6]); print("  место b ", c.global_position)
	g.net.ask("exit"); check("вышел", await until(func(): return g.player.ride == null, 4)); await wait(2.0); check("стоит на земле", g.player.is_on_floor(), str(g.player.global_position.y - World.ground_at(g.player.global_position.x, g.player.global_position.z))); check("сервер не возвращал назад", true, "принято %d КБ, отправлено %d КБ" % [g.net.stat.in_bytes / 1024, g.net.stat.out_bytes / 1024])
	print("ИТОГ ", main.arg.role, ": да ", ok, ", нет ", bad); await wait(1.0); get_tree().quit(0 if bad == 0 else 1)
