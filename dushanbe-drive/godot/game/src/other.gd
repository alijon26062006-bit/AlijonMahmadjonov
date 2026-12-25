class_name Other extends CharacterBody3D
## Чужой игрок: место и движение приходят по сети
var net: Net
var id := 0
var p: Dictionary
var body: Person
var tag: Label3D
var ride: Car
var shake := {} ## идёт рукопожатие
var step := 0.0
var feet: AudioStreamPlayer3D

func _init(net_: Net, id_: int) -> void: net = net_; id = id_; p = net.players[id]
func _ready() -> void:
	physics_interpolation_mode = PHYSICS_INTERPOLATION_MODE_OFF; collision_layer = 8; collision_mask = 0; global_position = p.pos; body = Person.new(); add_child(body); body.setup(p.look)
	var s := CollisionShape3D.new(); var c := CapsuleShape3D.new(); c.radius = 0.28; c.height = 1.76; s.shape = c; s.position.y = 0.88; add_child(s)
	tag = Label3D.new(); tag.text = p.name; tag.font_size = 44; tag.outline_size = 14; tag.pixel_size = 0.0032; tag.billboard = BaseMaterial3D.BILLBOARD_ENABLED; tag.position.y = 2.02; tag.no_depth_test = false; tag.visibility_range_end = 26; tag.modulate = Color(0.75, 0.8, 0.86) if id >= Net.BOT_ID else Color.WHITE; add_child(tag)
	feet = AudioStreamPlayer3D.new(); feet.stream = load("res://sound/step.wav"); feet.unit_size = 2.2; feet.max_distance = 22; add_child(feet)
func say(on: bool) -> void: tag.text = ("🎤 " if on else "") + p.name

func _process(dt: float) -> void:
	if shake: return
	if ride: return
	var v := net.view(p.buf)
	if v.is_empty(): return
	var was := global_position; global_position = v[1] if was.distance_to(v[1]) < 8 else v[1]; rotation.y = lerp_angle(rotation.y, v[2], minf(1, dt * 14)); body.pace(v[3], bool(v[4] & Net.ST_AIR)); steps(v[3], dt)
func steps(v: float, dt: float) -> void:
	if v < 0.3: step = 0.3; return
	step -= dt * v / (0.72 if v < 2.3 else 1.15)
	if step <= 0: step = 1.0; feet.pitch_scale = randf_range(0.88, 1.12); feet.volume_db = -9.0 if v < 2.3 else -4.0; feet.play()
