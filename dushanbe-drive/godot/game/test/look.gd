extends Node
## Снимки экранов: --test=look --out=папка/имя_
var main
func wait(t: float) -> void: await get_tree().create_timer(t).timeout
func snap(n: String) -> void:
	for i in 3: await get_tree().process_frame
	await RenderingServer.frame_post_draw; get_viewport().get_texture().get_image().save_png(main.arg.get("out", "/tmp/look_") + n + ".png"); print("снимок ", n)
func _ready() -> void:
	Quality.apply(2, main.world); Engine.max_physics_steps_per_frame = 60; var want: PackedStringArray = main.arg.get("only", "menu,walk,shake,car,inside").split(","); await wait(3.0)
	if "menu" in want: await snap("menu")
	main._play("host", ""); var g: Game = main.game; await wait(2.0); var p := g.player; p.yaw = 0.35; p.rotation.y = 0.2
	if "walk" in want: p.global_position += Vector3(0, 0, -3); p.move = Vector2(0, 1); await wait(0.6); await snap("walk")
	if "shake" in want:
		var b: Other = null
		for id in g.others: b = g.others[id]; break
		p.global_position = b.global_position + Vector3(1.2, 0.05, 0.9); main.net.players[1].pos = p.global_position; await wait(0.5); await snap("greet"); var d := b.global_position - p.global_position; p.yaw = atan2(-d.x, -d.z) + 1.3; main.net.ask("greet", [b.id]); var t := 0.0
		while (g.shakes.is_empty() or g.shakes[0].stage == 0 or g.shakes[0].t < 0.95) and t < 90: await get_tree().process_frame; t += get_process_delta_time()
		await snap("shake"); await wait(5.0)
	if "car" in want or "inside" in want:
		var n := 0
		for i in g.cars.size(): if g.cars[i].kind == "vaz2106": n = i; break
		var c := g.cars[n]; main.net.players[1].pos = c.global_position; p.global_position = c.global_position + c.global_basis.x * -1.6; await wait(0.3); main.net.ask("enter", [n]); print('A'); await wait(1.5); print('B'); await snap("sit"); c.global_position += c.global_basis.x * -4.2; c.lights = not "nolight" in main.arg; print('C'); main.hud.set_process(false); c.gas = 1.0; await wait(2.2); await snap("car"); p.inside = true; await wait(0.3); await snap("inside"); c.brake_ = 1.0; c.gas = 0; p.inside = false; await wait(0.5); await snap("stop")
	get_tree().quit()
