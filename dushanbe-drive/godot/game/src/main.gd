extends Node
## Начало: сервер без картинки (godot --headless -- --server) или игра с меню
var world: World
var net: Net
var game: Game
var hud: Hud
var menu: Menu
var voice: Voice
var cfg := ConfigFile.new()
var arg := {}
var pause: Control

func _ready() -> void:
	for a in OS.get_cmdline_user_args(): var q := a.trim_prefix("--").split("=", true, 1); arg[q[0]] = q[1] if q.size() > 1 else "1"
	net = Net.new(); net.name = "Net"; net.bots = int(arg.get("bots", "6"))
	if "server" in arg: _server(); return
	cfg.load("user://dushanbe.cfg"); DisplayServer.screen_set_keep_on(true); var cover := ColorRect.new(); cover.color = Color(0.055, 0.07, 0.09); cover.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT); var layer := CanvasLayer.new(); layer.layer = 10; add_child(layer); layer.add_child(cover); var l := Style.text("DUSHANBE DRIVE", 72, 800, Style.GOLD); l.set_anchors_and_offsets_preset(Control.PRESET_CENTER); l.grow_horizontal = Control.GROW_DIRECTION_BOTH; cover.add_child(l); var s := Style.text("Загружаем проспект Рудаки…", 30, 500, Style.SOFT); s.set_anchors_and_offsets_preset(Control.PRESET_CENTER); s.position.y += 70; s.grow_horizontal = Control.GROW_DIRECTION_BOTH; cover.add_child(s)
	await get_tree().process_frame; await get_tree().process_frame
	world = World.new(); add_child(world); add_child(net); voice = Voice.new(); voice.net = net; add_child(voice); game = Game.new(); game.net = net; game.world = world; game.voice = voice; add_child(game); var city := AudioStreamPlayer.new(); city.stream = load("res://sound/city.wav"); city.volume_db = -20; city.autoplay = true; add_child(city)
	Quality.apply(int(arg.get("gfx", cfg.get_value("gfx", "level", -1))), world); Quality.sound(cfg)
	net.joined_game.connect(_joined); net.failed.connect(func(w): _home(w)); net.left.connect(func(w): _home(w)); net.progress.connect(func(w): if menu: menu.say(w); menu.finder.paused = true); net.udp_off = "tcp" in arg
	if "shot" in arg: var sh = load("res://src/shot.gd").new(); add_child(sh); layer.hide(); sh.run(arg.shot, arg.get("out", "/tmp/")); return
	_home("")
	if "test" in arg: var t = load("res://test/%s.gd" % arg.test).new(); t.main = self; add_child(t)
	for i in 6: await get_tree().process_frame
	var tw := create_tween(); tw.tween_property(cover, "modulate:a", 0.0, 0.5); await tw.finished; layer.queue_free()

func _server() -> void:
	Engine.max_fps = 60; world = World.new(false); add_child(world); add_child(net); net.game_name = arg.get("name", "Сервер Душанбе"); var port := int(arg.get("port", str(Net.PORT))); var e := net.host(true, port)
	if e: printerr(e); get_tree().quit(1); return
	print("DUSHANBE DRIVE сервер работает: порт UDP ", port, ", мест ", Net.PLAYERS, ", ботов ", net.bots)

func _home(why: String) -> void:
	if voice: voice.toggle(false)
	game.finish(); if hud: hud.queue_free(); hud = null
	if pause: pause.queue_free(); pause = null
	if menu: menu.say(why); return
	menu = Menu.new(); menu.cfg = cfg; menu.world = world; add_child(menu); menu.say(why); menu.play.connect(_play)
func _play(how: String, address: String) -> void:
	net.my_name = cfg.get_value("me", "name", "Гость"); net.my_look = cfg.get_value("me", "look", "m1"); var port := int(arg.get("port", str(Net.PORT)))
	if how == "join" and address.count(":") == 1: port = int(address.get_slice(":", 1)); address = address.get_slice(":", 0)
	var e := net.host(false, port) if how == "host" else net.join(address, port)
	if e: menu.say(e)
func _joined() -> void:
	if menu: menu.queue_free(); menu = null
	hud = Hud.new(); hud.game = game; game.hud = hud; game.start(); add_child(hud); hud.player = game.player; hud.menu_wanted.connect(_pause)
	if net.is_host(): hud.say("Игра создана. Друзья в этом Wi-Fi увидят её в списке.")
func _pause() -> void:
	if pause: return
	pause = Control.new(); pause.theme = Style.theme(); pause.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT); add_child(pause); hud.hide(); var p := PanelContainer.new(); p.set_anchors_and_offsets_preset(Control.PRESET_CENTER); p.grow_horizontal = Control.GROW_DIRECTION_BOTH; p.grow_vertical = Control.GROW_DIRECTION_BOTH; p.custom_minimum_size.x = 620; pause.add_child(p); var v := VBoxContainer.new(); v.add_theme_constant_override("separation", 14); p.add_child(v); v.add_child(Style.text("Игроки", 40, 800))
	for id in net.players:
		if Net.bot(id): continue
		var r := HBoxContainer.new(); var n := Style.text(net.players[id].name + (" (вы)" if id == net.me else ""), 28, 600); n.size_flags_horizontal = Control.SIZE_EXPAND_FILL; r.add_child(n); v.add_child(r)
		if id != net.me: var b := Style.button("Включить голос" if voice.muted.get(id, false) else "Заглушить", func(): pass); b.pressed.connect(_mute.bind(id, b)); r.add_child(b)
	v.add_child(Style.button("Вернуться в игру", func(): pause.queue_free(); pause = null; hud.show(), true)); v.add_child(Style.button("Выйти в меню", func(): net.stop(); _home("")))
func _mute(id: int, b: Button) -> void: voice.muted[id] = not voice.muted.get(id, false); b.text = "Включить голос" if voice.muted[id] else "Заглушить"
func _process(dt: float) -> void: if hud and game.player: Quality.watch(hud.fps, dt, world)
func _notification(w: int) -> void:
	if w == NOTIFICATION_WM_GO_BACK_REQUEST and hud: _pause()
