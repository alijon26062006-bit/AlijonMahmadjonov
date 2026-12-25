extends Node
func _ready():
	add_child(World.new()); var x := -30.0
	for id in Person.LOOKS: var p := Person.new(); add_child(p); p.setup(id); p.position = Vector3(x, World.ground_at(x, -20) + 0.15, -20); p.rotation.y = PI; x += 0.9; print(id, " ", p.anim.get_animation_list(), " ", p.spot("shakeA", 0), " ", p.spot("shakeB", 0), " ", p.skel.get_bone_count())
	var a := Person.new(); var b := Person.new(); add_child(a); add_child(b); a.setup("m1"); b.setup("m4"); var m := Vector3(-27, World.ground_at(-27, -14) + 0.15, -14)
	for q in [a, b]: q.position = m; q.rotation.y = PI / 2
	a.anim.play("shakeA"); b.anim.play("shakeB"); a.anim.seek(1.1, true); b.anim.seek(1.1, true); a.anim.pause(); b.anim.pause()
	var c := Person.new(); add_child(c); c.setup("f1"); c.position = Vector3(-24, World.ground_at(-24, -14) + 0.15, -14); c.rotation.y = PI; c.anim.play("run"); c.anim.seek(0.3, true); c.anim.pause()
	var s = load("res://src/shot.gd").new(); add_child(s); s.run(OS.get_cmdline_user_args()[0], OS.get_cmdline_user_args()[1])
