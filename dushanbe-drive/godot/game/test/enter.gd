extends Node
## Вход нескольких игроков сразу: --test=enter --join=адрес --n=номер
var main
func _ready() -> void:
	var seen := 0; main.cfg.set_value("me", "name", "Игрок " + main.arg.n); main._play("join", main.arg.join)
	while "big" in main.arg and multiplayer.get_unique_id() < 2000000000: main.net.stop(); main._play("join", main.arg.join) # номер из верхних 7 %, где раньше вход ломался
	var g: Game = main.game
	for i in 60: await get_tree().create_timer(0.25).timeout; seen = maxi(seen, g.others.keys().filter(func(q): return not Net.bot(q)).size())
	print(main.arg.n, " (номер ", multiplayer.get_unique_id(), ") вижу людей: ", seen, " я есть: ", g.player != null and g.player.is_inside_tree()); get_tree().quit()
