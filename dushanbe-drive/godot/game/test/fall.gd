extends Node
var main
func _ready() -> void:
	main.net.bots = 0; var w: World = main.world; main.net.fresh_cars(); var N: Net = main.net
	for v in 6:
		var c := Car.make(N, v); w.add_child(c); await get_tree().physics_frame; await get_tree().physics_frame; var s := ""
		match v:
			1: c.continuous_cd = false
			2: c.center_of_mass_mode = RigidBody3D.CENTER_OF_MASS_MODE_AUTO
			3: c.collision_mask = 1
			4: c.can_sleep = true
			5: c.freeze_mode = RigidBody3D.FREEZE_MODE_STATIC
		c.driven = true; c.freeze = false
		for i in 40: await get_tree().physics_frame; if i % 8 == 0: s += " %.2f" % (c.global_position.y - World.ground_at(c.global_position.x, c.global_position.z))
		var q := PhysicsRayQueryParameters3D.create(c.global_position + Vector3(0, 3, 0), c.global_position - Vector3(0, 9, 0), 1); var h := w.get_world_3d().direct_space_state.intersect_ray(q); print(v, " ", c.kind, s, "  луч: ", h.get("position"), " ", h.get("normal"), " земля ", World.ground_at(c.global_position.x, c.global_position.z)); c.queue_free()
	get_tree().quit()
