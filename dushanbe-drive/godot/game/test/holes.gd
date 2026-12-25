extends Node
## Есть ли дорога под каждой машиной, под местом входа и вдоль путей ботов
var main
func _ready() -> void:
	main.net.bots = 0; main.net.fresh_cars(); await get_tree().physics_frame; await get_tree().physics_frame; var sp: PhysicsDirectSpaceState3D = main.world.get_world_3d().direct_space_state
	var ray := func(x: float, z: float) -> bool: var y := World.ground_at(x, z); return not sp.intersect_ray(PhysicsRayQueryParameters3D.create(Vector3(x, y + 3, z), Vector3(x, y - 3, z), 1)).is_empty()
	for i in main.net.cars.size(): var p: Vector3 = main.net.cars[i].pos; if not ray.call(p.x, p.z): print("нет дороги: машина ", i, " ", main.net.cars[i].kind, " ", p)
	var n := 0; var bad := 0
	for x in range(-80, 81, 4): for z in range(-300, 301, 10): n += 1; bad += int(not ray.call(x, z))
	print("точек ", n, ", пустых ", bad); get_tree().quit()
