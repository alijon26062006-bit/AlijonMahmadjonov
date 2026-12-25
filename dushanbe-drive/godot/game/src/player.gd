class_name Player extends CharacterBody3D
## Свой игрок и камера
var net: Net
var id := 0
var p: Dictionary
var body: Person
var cam: Camera3D
var ride: Car
var move := Vector2.ZERO ## джойстик: x вправо, y вперёд
var run := false
var want_jump := false
var yaw := 0.0
var pitch := -0.12
var dist := 3.1
var dist_now := 3.1
var v_now := 0.0
var shake := {}
var idle_cam := 0.0
var step := 0.0
var feet: AudioStreamPlayer
var tick := 0.0
var talk := false
var air := 0.0
var inside := false ## вид из салона
var cam_pos := Vector3.ZERO

func _init(net_: Net) -> void: net = net_; id = net.me; p = net.players[id]
func _ready() -> void:
	collision_layer = 8; collision_mask = 1 | 2 | 4; floor_max_angle = deg_to_rad(64); floor_snap_length = 0.35; global_position = p.pos; safe_margin = 0.02
	var s := CollisionShape3D.new(); var c := CapsuleShape3D.new(); c.radius = 0.28; c.height = 1.76; s.shape = c; s.position.y = 0.88; add_child(s)
	body = Person.new(); add_child(body); body.setup(p.look); cam = Camera3D.new(); cam.physics_interpolation_mode = PHYSICS_INTERPOLATION_MODE_OFF; cam.top_level = true; cam.near = 0.06; cam.far = 2600; cam.fov = 62; add_child(cam); cam.make_current(); feet = AudioStreamPlayer.new(); feet.stream = load("res://sound/step.wav"); add_child(feet); cam_pos = global_position + Vector3(0, 1.5, 0)

func look(rel: Vector2, k := 0.0042) -> void: yaw = wrapf(yaw - rel.x * k, -PI, PI); pitch = clampf(pitch - rel.y * k, -1.25, 0.9); idle_cam = 0.0

func _physics_process(dt: float) -> void:
	var st := 0; if talk: st |= Net.ST_TALK
	if ride: st |= Net.ST_SIT; global_position = ride.global_position; v_now = 0
	elif shake: velocity = Vector3.ZERO; v_now = shake.get("v", 0.0)
	else:
		var m := move.limit_length(1.0); var want := Vector3.ZERO
		if m.length() > 0.08: want = Basis(Vector3.UP, yaw) * Vector3(m.x, 0, -m.y).normalized() * (4.4 if run else lerpf(1.1, 3.0, clampf((m.length() - 0.15) / 0.75, 0, 1)))
		var flat := Vector3(velocity.x, 0, velocity.z).lerp(want, minf(1, dt * (11.0 if is_on_floor() else 2.5)))
		velocity.x = flat.x; velocity.z = flat.z
		if is_on_floor():
			air = 0; velocity.y = -0.5
			if want_jump: velocity.y = 4.4; air = 1
		else: velocity.y -= 9.81 * dt * 1.25; air += dt
		want_jump = false; move_and_slide(); v_now = Vector2(get_real_velocity().x, get_real_velocity().z).length()
		if want.length() > 0.1: rotation.y = lerp_angle(rotation.y, atan2(-want.x, -want.z), minf(1, dt * 11))
		if air > 0.18: st |= Net.ST_AIR
		body.pace(v_now, air > 0.18); _steps(dt)
		if global_position.y < World.ground_at(global_position.x, global_position.z) - 4: global_position.y = World.ground_at(global_position.x, global_position.z) + 1.0
	tick -= dt
	if tick <= 0:
		tick = 0.05; var car := {}
		if ride and p.seat == 0: car = {pos = ride.global_position, rot = ride.global_basis.get_rotation_quaternion(), vel = ride.linear_velocity, steer = ride.d.steer, flags = ride.d.flags}
		net.send_me(shake.get("at", global_position), rotation.y, v_now, st, car)

func _steps(dt: float) -> void:
	if v_now < 0.4 or air > 0.1: step = 0.25; return
	step -= dt * v_now / (0.72 if v_now < 2.3 else 1.15)
	if step <= 0: step = 1.0; feet.pitch_scale = randf_range(0.88, 1.12); feet.volume_db = -20.0 if v_now < 2.3 else -14.0; feet.play()

func _process(dt: float) -> void:
	idle_cam += dt; var t := get_global_transform_interpolated(); var space := get_world_3d().direct_space_state; var q := Basis(Vector3.UP, yaw) * Basis(Vector3.RIGHT, pitch); var pivot: Vector3; var far: float; var skip: Array[RID] = [get_rid()]
	if ride:
		var c := ride.get_global_transform_interpolated(); skip.append(ride.get_rid()); var head := atan2(c.basis.z.x, c.basis.z.z)
		if inside:
			var e := ride.seat_at(p.seat) + Vector3(0, 0.7, -0.06); cam.global_transform = Transform3D(c.basis.orthonormalized() * Basis(Vector3.UP, wrapf(yaw - head, -PI, PI)) * Basis(Vector3.RIGHT, pitch * 0.8), c * e); cam.fov = 68; body.visible = p.seat != 0 or true; body.skel.set_bone_pose_scale(body.skel.find_bone("Head"), Vector3.ONE * 0.001)
			if idle_cam > 1.2: yaw = lerp_angle(yaw, head, minf(1, dt * 3)); pitch = lerpf(pitch, -0.05, minf(1, dt * 2))
			return
		if idle_cam > 1.4 and absf(ride.speed()) > 1.5: yaw = lerp_angle(yaw, head if ride.speed() > -1 else head, minf(1, dt * 2.6)); pitch = lerpf(pitch, -0.17, minf(1, dt * 1.6))
		pivot = c.origin + Vector3(0, 1.35, 0); far = 5.6 + absf(ride.speed()) * 0.035; cam.fov = lerpf(cam.fov, 62 + minf(absf(ride.speed()) * 0.42, 16), minf(1, dt * 3)); cam_pos = pivot
	else:
		cam_pos.x = t.origin.x; cam_pos.z = t.origin.z; cam_pos.y = lerpf(cam_pos.y, t.origin.y + 1.52, minf(1, dt * 14)); pivot = cam_pos + q.x * 0.38; far = dist; cam.fov = lerpf(cam.fov, 62, minf(1, dt * 5))
	if inside == false and body.skel: body.skel.set_bone_pose_scale(body.skel.find_bone("Head"), Vector3.ONE)
	var to := pivot + q.z * far; var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(cam_pos, to + q.z * 0.25, 1 | 2 | 4, skip)); var want := far
	if hit: want = clampf(pivot.distance_to(hit.position) - 0.25, 0.45, far)
	dist_now = want if want < dist_now else lerpf(dist_now, want, minf(1, dt * 5)); body.visible = dist_now > 0.6 or ride != null
	cam.global_transform = Transform3D(q, pivot + q.z * dist_now)
	if ride and ride.bump > 0.01: cam.position += Vector3(randf() - 0.5, randf() - 0.5, 0) * ride.bump * 0.12
