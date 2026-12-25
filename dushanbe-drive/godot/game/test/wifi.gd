extends Node
## Поиск игры в своей сети: одна программа создаёт (--host), другая ищет. --test=wifi
var main
func _ready() -> void:
	if "host" in main.arg: main._play("host", ""); await get_tree().create_timer(14.0).timeout; get_tree().quit(); return
	await get_tree().create_timer(9.0).timeout; print("найдено игр: ", main.menu.finder.games); get_tree().quit()
