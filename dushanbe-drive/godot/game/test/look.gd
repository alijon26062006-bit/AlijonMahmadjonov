extends Node
## Снимки экранов: --test=look --out=папка/имя_
var main
func wait(t: float) -> void: await get_tree().create_timer(t).timeout
func snap(n: String) -> void:
	for i in 3: await get_tree().process_frame
	await RenderingServer.frame_post_draw; get_viewport().get_texture().get_image().save_png(main.arg.get("out", "/tmp/look_") + n + ".png"); print("снимок ", n, " треугольников ", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME), " вызовов ", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME), " видеопамять МБ ", int(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1e6))
func _ready() -> void:
	Quality.apply(int(main.arg.get("gfx", "2")), main.world); Engine.max_physics_steps_per_frame = 60; var want: PackedStringArray = main.arg.get("only", "menu,walk,shake,car,inside").split(","); await wait(3.0)
	if "menu" in want: await snap("menu")
	main._play("host", ""); var g: Game = main.game; await wait(2.0); var p := g.player; p.yaw = 0.35; p.rotation.y = 0.2
	if "walk" in want: p.global_position += Vector3(0, 0, -3); p.move = Vector2(0, 1); await wait(0.6); await snap("walk")
	if "shake" in want:
		for q in main.net._bots: q.wait = 9999.0
		await wait(1.0)
		var b: Other = null
		for id in g.others: b = g.others[id]; break
		p.global_position = b.global_position + Vector3(1.2, 0.05, 0.9); main.net.players[1].pos = p.global_position; await wait(0.5); await snap("greet"); print("рядом ", p.global_position.distance_to(b.global_position)); var d := b.global_position - p.global_position; p.yaw = atan2(-d.x, -d.z) + 1.3; Engine.time_scale = 0.12; main.net.ask("greet", [b.id]); var t := 0.0
		while (g.shakes.is_empty() or g.shakes[0].stage == 0 or g.shakes[0].t < 0.8) and t < 90: await get_tree().process_frame; t += get_process_delta_time() / Engine.time_scale
		Engine.time_scale = 0.004; print("момент пожатия ", g.shakes[0].t if g.shakes else -1.0); await snap("shake"); print("кисти: ", p.body.at_bone("R_Finger2").distance_to(b.body.at_bone("R_Finger2"))); Engine.time_scale = 1.0
	if "car" in want or "inside" in want:
		var n := 0
		for i in g.cars.size(): if g.cars[i].kind == "vaz2106": n = i; break
		var c := g.cars[n]; main.net.players[1].pos = c.global_position; p.global_position = c.global_position + c.global_basis.x * -1.6; await wait(0.3); main.net.ask("enter", [n]); print('A'); await wait(1.5); print('B'); await snap("sit"); c.global_position += c.global_basis.x * -4.2; c.lights = not "nolight" in main.arg; print('C'); main.hud.set_process(false); c.gas = 1.0; await wait(2.2); await snap("car"); p.inside = true; await wait(0.3); await snap("inside"); c.brake_ = 1.0; c.gas = 0; p.inside = false; await wait(0.5); await snap("stop")
	if "driver" in want:
		var n := 0
		for i in g.cars.size(): if g.cars[i].kind == main.arg.get("kind", "vaz2106"): n = i; break
		var c := g.cars[n]; main.net.players[1].pos = c.global_position; p.global_position = c.global_position + c.global_basis.x * -1.6; await wait(0.3); main.net.ask("enter", [n]); await wait(1.5); main.hud.hide(); var cam := Camera3D.new(); cam.fov = 45; add_child(cam); cam.global_position = c.to_global(Vector3(-2.6, 1.5, -2.6)); cam.look_at(c.to_global(Vector3(0, 0.95, -0.2))); cam.make_current(); print("человек виден ", p.body.is_visible_in_tree(), " ", c.to_local(p.body.at_bone("Head")), " голова ", p.body.skel.get_bone_pose_scale(p.body.skel.find_bone("Head"))); await snap("driver")
	get_tree().quit()
