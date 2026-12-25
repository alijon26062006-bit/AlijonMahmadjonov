extends Node
## Снимки для проверки: godot -- --shot=имя:x,y,z,tx,ty,tz[,угол];…  Высоты — над землёй.
func run(list: String, out: String) -> void:
	var cam := Camera3D.new(); cam.fov = 60; cam.far = 3000; cam.near = 0.08; cam.physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF; add_child(cam); cam.make_current()
	for s in list.split(";", false):
		var a := s.split(":"); var v := a[1].split_floats(","); cam.global_position = Vector3(v[0], v[1] + World.ground_at(v[0], v[2]), v[2]); cam.look_at(Vector3(v[3], v[4] + World.ground_at(v[3], v[5]), v[5])); cam.fov = v[6] if v.size() > 6 else 60.0
		for i in 5: await get_tree().process_frame
		await RenderingServer.frame_post_draw; get_viewport().get_texture().get_image().save_png(out + a[0] + ".png"); print("снимок ", a[0], " треугольников ", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME), " вызовов ", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME))
	get_tree().quit()
