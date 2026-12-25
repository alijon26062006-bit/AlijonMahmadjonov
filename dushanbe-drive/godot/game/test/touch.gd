extends Node
## Пальцы: меню, джойстик, камера, кнопки машины — настоящими событиями касания. --test=touch
var main
var bad := 0
func check(n: String, yes: bool, more = "") -> void: print("  да   " if yes else "  НЕТ  ", n, "  ", more); bad += int(not yes)
func wait(t: float) -> void: await get_tree().create_timer(t).timeout
func touch(i: int, at: Vector2, down: bool) -> void: var e := InputEventScreenTouch.new(); e.index = i; e.position = get_viewport().get_final_transform() * at; e.pressed = down; Input.parse_input_event(e)
func drag(i: int, at: Vector2, by: Vector2) -> void: var e := InputEventScreenDrag.new(); e.index = i; e.position = get_viewport().get_final_transform() * at; e.relative = get_viewport().get_final_transform().basis_xform(by); Input.parse_input_event(e)
func tap(at: Vector2) -> void: touch(0, at, true); await wait(0.1); touch(0, at, false); await wait(0.2)
func find(n: Node, t: String) -> Button:
	for b in n.find_children("*", "Button", true, false): if b.text.begins_with(t) and b.is_visible_in_tree(): return b
	return null
func _ready() -> void:
	main.net.bots = 0; await wait(1.0); await tap(find(main.menu, "Настройки").get_global_rect().get_center()); check("кнопка «Настройки»", find(main.menu, "Назад") != null); await tap(find(main.menu, "Быстро").get_global_rect().get_center()); check("выбор графики", Quality.level == 0 and not Quality.auto)
	await tap(find(main.menu, "Авто").get_global_rect().get_center()); main.menu._main(); await wait(0.3); await tap(find(main.menu, "Создать игру").get_global_rect().get_center()); await wait(1.0); check("кнопка «Создать игру»", main.hud != null and main.game.player != null)
	var h: Hud = main.hud; var p: Player = main.game.player; var from := p.global_position; p.yaw = 0; print("  экран ", h.size); touch(1, Vector2(300, 800), true); await wait(0.05); drag(1, Vector2(300, 700), Vector2(0, -100)); await wait(1.5); check("джойстик ведёт вперёд", (p.global_position - from).z < -2, "%.1f м" % from.distance_to(p.global_position))
	var y := p.yaw; touch(2, Vector2(1200, 400), true); drag(2, Vector2(1100, 400), Vector2(-100, 0)); await wait(0.1); check("второй палец крутит камеру, первый всё ещё идёт", absf(p.yaw - y) > 0.2 and p.move.length() > 0.5, "%.2f" % (p.yaw - y)); touch(1, Vector2(300, 700), false); touch(2, Vector2(1100, 400), false); await wait(0.5); check("отпустил — остановился", p.v_now < 0.2)
	touch(0, h.keys.jump.at, true); await wait(0.25); check("прыжок", not p.is_on_floor()); touch(0, h.keys.jump.at, false); await wait(1.0)
	var c: Car = main.game.cars[3]; p.global_position = c.global_position + c.global_basis.x * -1.7 + Vector3(0, 0.2, 0); main.net.players[1].pos = p.global_position; await wait(0.6); check("подсказка «Сесть в машину»", h.act == "car"); await tap(h.keys.act.at); await wait(0.8); check("сел кнопкой", p.ride == c and h.driving)
	touch(0, h.keys.gas.at, true); touch(1, h.keys.left.at, true); await wait(1.2); check("газ и руль двумя пальцами", c.gas == 1.0 and c.turn == 1.0 and c.kmh() > 5, "%d км/ч" % c.kmh()); drag(1, h.keys.right.at, Vector2(100, 0)); await wait(0.1); check("палец соскользнул на другую стрелку", c.turn == -1.0); touch(0, h.keys.gas.at, false); touch(1, h.keys.right.at, false); await tap(h.keys.light.at); check("фары", c.lights); touch(0, h.keys.brake.at, true); await until_stop(c); touch(0, h.keys.brake.at, false); await tap(h.keys.exit.at); await wait(0.8); check("вышел кнопкой", p.ride == null)
	await tap(h.keys.menu.at); check("меню игроков", main.pause != null); await tap(find(main.pause, "Выйти").get_global_rect().get_center()); await wait(0.5); check("выход в меню", main.menu != null and main.hud == null); print("ИТОГ: нет ", bad); get_tree().quit()
func until_stop(c: Car) -> void:
	for i in 300: await get_tree().physics_frame; if c.speed() < 0.5: return
