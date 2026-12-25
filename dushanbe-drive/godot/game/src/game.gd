class_name Game extends Node
## Связывает улицу, игроков, машины, голос и кнопки
var net: Net
var world: World
var voice: Voice
var hud: Hud
var player: Player
var others := {}
var cars: Array[Car] = []
var ready_cars := false

func start() -> void:
	if not ready_cars:
		ready_cars = true
		for i in net.cars.size(): var c := Car.make(net, i); cars.append(c); world.add_child(c)
	else: for i in cars.size(): cars[i].d = net.cars[i]; cars[i].drive(false); cars[i].global_transform = Transform3D(Basis(net.cars[i].rot), net.cars[i].pos)
	player = Player.new(net); world.add_child(player); if hud: hud.player = player
	for id in net.players: _in(id); if net.players[id].car >= 0: _seat(id, net.players[id].car, net.players[id].seat, net.players[id].pos)
	if not net.player_in.is_connected(_in): net.player_in.connect(_in); net.player_out.connect(_out); net.seated.connect(_seat); net.greet_started.connect(_greet); net.waved.connect(_wave); net.moved_back.connect(func(at): if player and not player.ride and not player.shake: player.global_position = at; player.reset_physics_interpolation())
func finish() -> void:
	for id in others.keys(): _out(id)
	if player: player.queue_free(); player = null
	for c in cars: c.drive(false)

func _wave(id: int) -> void:
	var b = who(id)
	if b and not b.ride and not b.shake: b.body.once("wave")
func who(id: int): return player if player and id == net.me else others.get(id)
func _in(id: int) -> void:
	if id == net.me or id in others or not player: return
	var o := Other.new(net, id); others[id] = o; world.add_child(o)
	if voice and not Net.bot(id): voice.mouth(id, o)
func _out(id: int) -> void:
	if id in others: _leave(others[id]); others[id].queue_free(); others.erase(id)

func _leave(b) -> void:
	if not b.ride: return
	b.ride = null; b.body.reparent(b, false); b.body.transform = Transform3D.IDENTITY; b.body.held = 0; b.body.now = ""; for c in b.get_children(): if c is CollisionShape3D: c.disabled = false
	if b.body.skel: b.body.skel.set_bone_pose_scale(b.body.skel.find_bone("Head"), Vector3.ONE)

func _seat(id: int, car: int, seat: int, at: Vector3) -> void:
	var b = who(id); if not b: return
	if car >= 0:
		var c := cars[car]; b.ride = c; b.shake = {}; c.open_door(seat); for q in b.get_children(): if q is CollisionShape3D: q.set_deferred("disabled", true)
		b.body.reparent(c); b.body.held = 0; b.body.pace(0, false, true); var pelvis: Vector3 = b.body.skel.get_bone_global_rest(0).origin; pelvis = seat_pose(b.body); var to := Transform3D(Basis.IDENTITY, c.seat_at(seat) - pelvis); var tw := create_tween(); tw.tween_property(b.body, "transform", to, 0.45).set_trans(Tween.TRANS_SINE)
		if b is Other: b.tag.reparent(c); b.tag.position = c.seat_at(seat) + Vector3(0, 1.15, 0)
		if b == player:
			player.inside = false; player.yaw = c.global_rotation.y
			if seat == 0: c.drive(true)
			if hud: hud.mode(true, seat == 0)
	else:
		var c: Car = b.ride; if not c: return
		c.open_door(b.p.seat if b is Player else 0); if b == player: c.drive(false); c.global_transform = Transform3D(Basis(c.d.rot), c.d.pos)
		if b is Other: b.tag.reparent(b); b.tag.position = Vector3(0, 2.02, 0)
		_leave(b); b.global_position = at; b.reset_physics_interpolation(); if b == player: player.velocity = Vector3.ZERO; if hud: hud.mode(false, false)
static func seat_pose(b: Person) -> Vector3:
	var a := b.anim.get_animation("sit"); for k in a.get_track_count(): if a.track_get_type(k) == Animation.TYPE_POSITION_3D and String(a.track_get_path(k)).ends_with(":Pelvis"): return b.skel.transform * a.position_track_interpolate(k, 0.0)
	return Vector3(0, 0.5, 0)

## рукопожатие двух живых игроков: оба подходят на места и жмут руки по одной записи движения
var shakes: Array[Dictionary] = []
func _greet(a: int, b: int, mid: Vector3, yaw: float) -> void:
	var A = who(a); var B = who(b)
	if not A or not B or A.ride or B.ride: return
	var s := {a = A, b = B, t = 0.0, stage = 0, mid = mid, yaw = yaw, from = [A.global_position, B.global_position], turn = [A.rotation.y, B.rotation.y]}; var near := 9.0; var need := 0.25
	for i in 2:
		var q = [A, B][i]; var fin: Vector3 = mid + Basis(Vector3.UP, yaw) * q.body.spot(["shakeA", "shakeB"][i], q.body.anim.get_animation(["shakeA", "shakeB"][i]).length); fin.y = q.global_position.y; q.shake = {v = 0.0, at = fin}; q.body.held = 0; var to: Vector3 = mid + Basis(Vector3.UP, yaw) * q.body.spot(["shakeA", "shakeB"][i], 0.0); to.y = q.global_position.y; s["to%d" % i] = to; near = q.global_position.distance_to(to); need = maxf(need, near / 1.7)
	s.walk = minf(need, 1.2); shakes.append(s)
	for i in 2: var q = [A, B][i]; q.body.pace(s.from[i].distance_to(s["to%d" % i]) / s.walk)
func _shakes(dt: float) -> void:
	for s in shakes.duplicate():
		var gone: bool = not is_instance_valid(s.a) or not is_instance_valid(s.b) or s.a.ride or s.b.ride
		if gone:
			shakes.erase(s)
			for q in [s.a, s.b]: if is_instance_valid(q): q.shake = {}; q.body.held = 0
			continue
		s.t += dt; var two := [s.a, s.b]
		if s.stage == 0:
			var k := smoothstep(0.0, 1.0, minf(s.t / s.walk, 1.0))
			for i in 2: two[i].global_position = s.from[i].lerp(s["to%d" % i], k); two[i].rotation.y = lerp_angle(s.turn[i], s.yaw + (PI if i else 0.0), k)
			if s.t < s.walk: continue
			s.stage = 1; s.t = 0.0
			for i in 2: var q = two[i]; q.global_position = Vector3(s.mid.x, q.global_position.y, s.mid.z); q.rotation.y = s.yaw; q.reset_physics_interpolation(); s.long = q.body.once(["shakeA", "shakeB"][i], 0.0); q.body.held = 99
		var w := smoothstep(0.35, 0.62, s.t) * (1.0 - smoothstep(1.66, 1.95, s.t))
		if w > 0: var m: Vector3 = (s.a.body.at_bone("R_Finger2") + s.b.body.at_bone("R_Finger2")) / 2; s.a.body.reach(m, w); s.b.body.reach(m, w)
		if s.t >= s.long:
			shakes.erase(s)
			for i in 2:
				var q = two[i]; var y: float = q.global_position.y; q.global_position = Vector3(s.mid.x, y, s.mid.z) + Basis(Vector3.UP, s.yaw) * q.body.spot(["shakeA", "shakeB"][i], s.long); q.rotation.y = s.yaw + (PI if i else 0.0); q.reset_physics_interpolation(); q.body.held = 0; q.body.now = ""; q.body.anim.play("idle", 0.0); q.shake = {}
				if q is Other: q.p.buf.clear()

func nearest_car() -> int:
	var best := -1; var far := 3.4
	for i in cars.size(): var q := cars[i].to_local(player.global_position); var w: float = cars[i].spec.w / 2; var L: float = cars[i].spec.L; var e := Vector2(maxf(absf(q.x) - w, 0), maxf(absf(q.z) - L, 0)).length(); if e < 1.5 and e < far and 0 in net.cars[i].seats: far = e; best = i
	return best
func nearest_person() -> int:
	var best := 0; var far := 3.0
	for id in others: var e: float = others[id].global_position.distance_to(player.global_position); if e < far and not others[id].ride and not others[id].shake: far = e; best = id
	return best
func _init() -> void: process_priority = 100 # руки подгоняются после анимаций кадра
func _process(dt: float) -> void:
	_shakes(dt)
	if not player or not voice: return
	player.talk = voice.talking
	for id in others: var o: Other = others[id]; o.say(voice.is_talking(id))
