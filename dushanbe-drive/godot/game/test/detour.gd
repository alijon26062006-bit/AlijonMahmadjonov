extends Node
## Обходной путь: --test=detour --join=адрес. Печатает, что видит игрок в меню, и чем кончился вход.
var main
func _ready() -> void:
	var t := Time.get_ticks_msec(); main.net.progress.connect(func(w): print("%.1f с: %s" % [(Time.get_ticks_msec() - t) / 1000.0, w])); main.net.failed.connect(func(w): print("%.1f с: отказ — %s; надпись в меню: %s" % [(Time.get_ticks_msec() - t) / 1000.0, w, main.menu.info.text]); get_tree().quit())
	main.net.joined_game.connect(func(): print("%.1f с: вошёл, по TCP: %s" % [(Time.get_ticks_msec() - t) / 1000.0, main.net.by_tcp])); main.net.left.connect(func(w): print("%.1f с: %s" % [(Time.get_ticks_msec() - t) / 1000.0, w]); get_tree().quit())
	main.cfg.set_value("me", "name", "Проверка"); main._play("join", main.arg.join); await get_tree().create_timer(float(main.arg.get("sec", "30"))).timeout; print("людей и ботов вижу: ", main.game.others.size()); get_tree().quit()
