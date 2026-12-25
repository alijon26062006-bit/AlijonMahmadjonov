class_name Person extends Node3D
## Человек: модель, одежда, движения. Кто им управляет — игрок рядом, сеть или бот — здесь не важно.
const LOOKS := ["m1", "m4", "m2", "m3", "f1", "f2"]
const WALK := 1.402; const RUN := 3.075
static var mats := {}
var anim: AnimationPlayer
var skel: Skeleton3D
var model: Node3D
var look := ""
var scale_leg := 1.0
var now := ""
var held := 0.0 ## пока идёт отдельное движение (рукопожатие, приветствие), ходьба не вмешивается

static func material(n: String) -> Material:
	if n in mats: return mats[n]
	var m := StandardMaterial3D.new(); var base := n.trim_suffix("_hair"); var hair := n.ends_with("_hair")
	if hair:
		if not ResourceLoader.exists("res://people/%s.webp" % n): m.albedo_color = Color(0.03, 0.025, 0.02); m.roughness = 0.7; mats[n] = m; return m
		m.albedo_texture = Mat.t("people/" + n); m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR; m.alpha_scissor_threshold = 0.35; m.alpha_antialiasing_mode = BaseMaterial3D.ALPHA_ANTIALIASING_ALPHA_TO_COVERAGE; m.cull_mode = BaseMaterial3D.CULL_DISABLED; m.roughness = 0.6
	else:
		m.albedo_texture = Mat.t("people/" + base); m.normal_enabled = true; m.normal_texture = Mat.t("people/%s_n" % base); m.normal_scale = 1.0; m.roughness = 0.62 if n.ends_with("_head") else 0.86; m.metallic_specular = 0.4; m.rim_enabled = n.ends_with("_head"); m.rim = 0.15
	mats[n] = m; return m

func setup(id: String) -> void:
	if look == id: return
	if model: model.queue_free()
	look = id; model = load("res://people/%s.glb" % id).instantiate(); add_child(model); anim = model.find_children("*", "AnimationPlayer", true, false)[0]; skel = model.find_children("*", "Skeleton3D", true, false)[0]
	Mat.dress(model, Person.material); anim.playback_default_blend_time = 0.22; now = ""
	for m: MeshInstance3D in model.find_children("*", "MeshInstance3D", true, false): m.lod_bias = 2.0
	pace(0)

func play(n: String, blend := -1.0, speed := 1.0) -> void:
	if now == n and anim.is_playing(): anim.speed_scale = speed; return
	now = n; anim.play(n, blend); anim.speed_scale = speed

func once(n: String, blend := 0.25) -> float:
	now = n; anim.stop(true); anim.play(n, blend); anim.speed_scale = 1.0; held = anim.get_animation(n).length - 0.2; return held

func pace(v: float, air := false, sit := false) -> void:
	if held > 0: return
	if sit: play("sit", 0.0)
	elif air: play("jump", 0.12)
	elif v < 0.12: play("idle", 0.25)
	elif v < 2.3: play("walk", 0.2, v / WALK)
	else: play("run", 0.2, v / RUN)

func _process(dt: float) -> void:
	if held > 0: held -= dt

## где стоит человек в начале и в конце движения относительно середины (таз по полу) и куда он смотрит
func spot(n: String, t: float) -> Vector3:
	var a := anim.get_animation(n); var i := skel.find_bone("Pelvis")
	for k in a.get_track_count():
		if a.track_get_type(k) == Animation.TYPE_POSITION_3D and String(a.track_get_path(k)).ends_with(":Pelvis"): var p := a.position_track_interpolate(k, t); p = skel.get_parent().transform * skel.transform * p; p.y = 0; return p
	push_error("нет таза"); return Vector3.ZERO

func at_bone(n: String) -> Vector3: return skel.global_transform * skel.get_bone_global_pose(skel.find_bone(n)).origin
## правая рука тянется так, чтобы костяшки пришли в точку goal; w — насколько сильно
func reach(goal: Vector3, w: float) -> void:
	var ia := skel.find_bone("R_UpperArm"); var ib := skel.find_bone("R_Forearm"); var ic := skel.find_bone("R_Hand"); var A := skel.get_bone_global_pose(ia); var B := skel.get_bone_global_pose(ib); var C := skel.get_bone_global_pose(ic); var E := skel.get_bone_global_pose(skel.find_bone("R_Finger2")).origin
	var T := C.origin + (skel.global_transform.affine_inverse() * goal - E) * w; var a := A.origin.distance_to(B.origin); var b := B.origin.distance_to(C.origin); var d := clampf(A.origin.distance_to(T), absf(a - b) + 0.01, a + b - 0.005)
	var n := (B.origin - A.origin).cross(C.origin - B.origin).normalized(); if n.length() < 0.5: return
	var now_ := (A.origin - B.origin).angle_to(C.origin - B.origin); var need := acos(clampf((a * a + b * b - d * d) / (2 * a * b), -1, 1)); var bend := Basis(n, now_ - need); var fb := bend * B.basis; var c1 := B.origin + bend * (C.origin - B.origin)
	var turn := Basis(Quaternion((c1 - A.origin).normalized(), (T - A.origin).normalized())); var ga := turn * A.basis; var gb := turn * fb
	skel.set_bone_pose_rotation(ia, (skel.get_bone_global_pose(skel.get_bone_parent(ia)).basis.orthonormalized().inverse() * ga.orthonormalized()).get_rotation_quaternion()); skel.set_bone_pose_rotation(ib, (ga.orthonormalized().inverse() * gb.orthonormalized()).get_rotation_quaternion()); skel.set_bone_pose_rotation(ic, (gb.orthonormalized().inverse() * C.basis.orthonormalized()).get_rotation_quaternion())
