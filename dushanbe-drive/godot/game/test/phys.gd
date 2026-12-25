extends Node
## Физика без сети: --test=phys [--car=номер]
var main
func wait(t: float) -> void: await get_tree().create_timer(t).timeout
func _ready() -> void:
	main.net.bots = 0; main._play("host", ""); var g: Game = main.game; await get_tree().process_frame; main.hud.set_process(false); var p := g.player; await wait(1.5)
	print("кадров ", Engine.get_frames_per_second(), " такт физики мс ", Performance.get_monitor(Performance.TIME_PHYSICS_PROCESS) * 1000, " кадр мс ", Performance.get_monitor(Performance.TIME_PROCESS) * 1000, " тактов ", Engine.get_physics_frames())
	print("стоит: пол ", p.is_on_floor(), " над землёй ", p.global_position.y - World.ground_at(p.global_position.x, p.global_position.z)); p.yaw = 0; p.move = Vector2(0, 1)
	for i in 4: await wait(0.4); print(" ход v=%.2f пол=%s y=%.3f" % [p.v_now, p.is_on_floor(), p.global_position.y - World.ground_at(p.global_position.x, p.global_position.z)])
	p.move = Vector2.ZERO; g.cars.map(func(q): q.contact_monitor = true; q.max_contacts_reported = 6); var n := int(main.arg.get("car", "0")); var c := g.cars[n]; p.global_position = c.global_position + c.global_basis.x * -1.6 + Vector3(0, 0.3, 0); main.net.players[1].pos = p.global_position; await wait(0.3); main.net.ask("enter", [n]); await wait(0.6); print(c.kind, " за рулём ", p.ride == c, " масса ", c.mass)
	for i in 3: await wait(0.3); print(" стоит y=%.3f колёса на земле %s наклон %.3f" % [c.global_position.y - World.ground_at(c.global_position.x, c.global_position.z), c.wheels.map(func(w): return w.is_in_contact()), c.global_basis.y.y])
	c.global_position += c.global_basis.x * -4.2; c.reset_physics_interpolation(); c.contact_monitor = true; c.max_contacts_reported = 8; var hits := []; c.body_entered.connect(func(b): if not b.name in hits: hits.append(b.name)); await wait(0.5)
	var from := c.global_position; var t0 := Time.get_ticks_msec(); c.gas = 1.0; var hundred := 0.0
	for i in 50: await wait(0.1); if c.kmh() >= 60 and hundred == 0.0: hundred = (Time.get_ticks_msec() - t0) / 1000.0
	print(" газ 5 с: %d км/ч, до 60 за %.1f с, вперёд %.1f м, y=%.3f сила %.0f касание %s" % [c.kmh(), hundred, (c.global_position - from).dot(-c.global_basis.z), c.global_position.y - World.ground_at(c.global_position.x, c.global_position.z), c.engine_force, c.wheels.map(func(w): return w.is_in_contact())]); c.gas = 0.0; c.brake_ = 1.0; from = c.global_position; var v := c.kmh(); var t := Time.get_ticks_msec()
	while c.kmh() > 1 and Time.get_ticks_msec() - t < 8000: await get_tree().physics_frame
	print(" тормоз с %d: путь %.1f м за %.1f с" % [v, c.global_position.distance_to(from), (Time.get_ticks_msec() - t) / 1000.0]); c.brake_ = 0; await wait(0.4); c.brake_ = 1.0; await wait(1.6); print(" задний ход: %.1f км/ч" % (c.speed() * 3.6)); c.brake_ = 0; c.hand = true; await wait(1.2); print(" ручник: ", c.kmh(), " км/ч"); c.hand = false; c.gas = 0.35; await wait(1.0); c.turn = 1.0; var h := c.global_rotation.y; await wait(1.0); print(" руль влево 1 с: %.0f° (плюс — влево), ровно %.2f, %d км/ч" % [rad_to_deg(wrapf(c.global_rotation.y - h, -PI, PI)), c.global_basis.y.y, c.kmh()]); print(" задето: ", hits); get_tree().quit()
