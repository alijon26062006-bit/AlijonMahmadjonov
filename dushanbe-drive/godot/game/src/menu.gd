class_name Menu extends Control
## Первый экран: имя, внешность, создать игру или войти. Фон — сама улица.
signal play(how: String, address: String)
signal back
signal leave
var cfg: ConfigFile
var world: World
var doll: Person
var cam: Camera3D
var finder: Finder
var list: VBoxContainer
var info: Label
var nick: LineEdit
var addr: LineEdit
var side: PanelContainer
var pick := 0
var title: Label
var t := 0.0

func _ready() -> void:
	set_anchors_and_offsets_preset(PRESET_FULL_RECT); theme = Style.theme(); mouse_filter = MOUSE_FILTER_IGNORE; pick = maxi(0, Person.LOOKS.find(cfg.get_value("me", "look", "m1")))
	doll = Person.new(); world.add_child(doll); var at := Vector3(-27.7, 0, -23.5); at.y = World.ground_at(at.x, at.z) + 0.15; doll.position = at; doll.rotation.y = PI; doll.setup(Person.LOOKS[pick]); cam = Camera3D.new(); cam.physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF; cam.far = 2600; cam.near = 0.06; cam.fov = 38; world.add_child(cam); cam.position = at + Vector3(-1.05, 1.35, 4.3); cam.look_at(at + Vector3(-1.25, 1.08, 0)); cam.make_current(); finder = Finder.new(); add_child(finder); finder.found.connect(_games); _main()

func _panel(left := true, w := 640.0) -> VBoxContainer:
	if side: side.queue_free()
	side = PanelContainer.new(); add_child(side); side.set_anchors_and_offsets_preset(PRESET_LEFT_WIDE if left else PRESET_CENTER); side.offset_left = 56; side.offset_top = 40; side.offset_bottom = -40; side.offset_right = 56 + w; var s := ScrollContainer.new(); s.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED; side.add_child(s); var v := VBoxContainer.new(); v.size_flags_horizontal = SIZE_EXPAND_FILL; v.add_theme_constant_override("separation", 16); s.add_child(v); return v

func _main() -> void:
	var v := _panel(); v.add_child(Style.text("DUSHANBE DRIVE", 54, 800, Style.GOLD)); v.add_child(Style.text("Проспект Рудаки. Живые игроки, живой голос.", 26, 500, Style.SOFT))
	v.add_child(Style.text("Имя", 24, 600, Style.SOFT)); nick = LineEdit.new(); nick.text = cfg.get_value("me", "name", ""); nick.placeholder_text = "Как вас зовут"; nick.max_length = 16; nick.custom_minimum_size.y = 74; nick.text_changed.connect(func(_t): save()); v.add_child(nick)
	var r := HBoxContainer.new(); r.add_theme_constant_override("separation", 14); v.add_child(r); var a := Style.button("◀", func(): _look(-1)); var b := Style.button("▶", func(): _look(1)); a.custom_minimum_size.x = 92; b.custom_minimum_size.x = 92; var l := Style.text("Внешность", 28, 600); l.size_flags_horizontal = SIZE_EXPAND_FILL; l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER; l.vertical_alignment = VERTICAL_ALIGNMENT_CENTER; r.add_child(a); r.add_child(l); r.add_child(b)
	v.add_child(HSeparator.new()); v.add_child(Style.button("Создать игру на этом телефоне", func(): _go("host", ""), true)); list = VBoxContainer.new(); list.add_theme_constant_override("separation", 10); v.add_child(Style.text("Игры в вашей сети Wi-Fi", 24, 600, Style.SOFT)); v.add_child(list); _games(finder.games)
	v.add_child(Style.text("Сервер в интернете", 24, 600, Style.SOFT)); var h := HBoxContainer.new(); h.add_theme_constant_override("separation", 14); addr = LineEdit.new(); addr.placeholder_text = "адрес сервера"; addr.text = cfg.get_value("net", "address", ""); addr.custom_minimum_size.y = 74; addr.size_flags_horizontal = SIZE_EXPAND_FILL; addr.text_changed.connect(func(_t): save()); h.add_child(addr); var j := Style.button("Войти", func(): _go("join", addr.text.strip_edges())); h.add_child(j); v.add_child(h)
	info = Style.text("", 26, 600, Color("ff9d7a")); info.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART; v.add_child(info); v.add_child(Style.button("Настройки", _settings))

func _games(g: Dictionary) -> void:
	if not is_instance_valid(list): return
	for c in list.get_children(): c.queue_free()
	if g.is_empty(): var l := Style.text("Пока не найдено. На втором телефоне нажмите «Создать игру», и она появится здесь.", 24, 500, Style.SOFT); l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART; list.add_child(l)
	for ip in g: list.add_child(Style.button("%s — игроков %d" % [g[ip].name, g[ip].players], _go.bind("join", ip), true))

func _look(k: int) -> void: pick = posmod(pick + k, Person.LOOKS.size()); doll.setup(Person.LOOKS[pick]); save()
func save() -> void: cfg.set_value("me", "name", nick.text); cfg.set_value("me", "look", Person.LOOKS[pick]); cfg.set_value("net", "address", addr.text if addr else ""); cfg.save("user://dushanbe.cfg")
func say(s: String) -> void:
	finder.paused = false
	if is_instance_valid(info): info.text = s
func _go(how: String, a: String) -> void:
	save()
	if how == "join" and a == "": say("Введите адрес сервера"); return
	say("Подключаемся…"); finder.paused = how == "join"; play.emit(how, a)

func _settings() -> void:
	var v := _panel(); v.add_child(Style.text("Настройки", 44, 800)); v.add_child(Style.text("Графика", 24, 600, Style.SOFT)); var r := HBoxContainer.new(); r.add_theme_constant_override("separation", 12); v.add_child(r); var now_: int = cfg.get_value("gfx", "level", -1)
	for q in [[-1, "Авто"], [0, "Быстро"], [1, "Средне"], [2, "Красиво"]]: var b := Style.button(q[1], func(): cfg.set_value("gfx", "level", q[0]); cfg.save("user://dushanbe.cfg"); Quality.apply(q[0], world); _settings(), q[0] == now_); b.size_flags_horizontal = SIZE_EXPAND_FILL; r.add_child(b)
	var note := Style.text("«Авто» само снижает чёткость, если телефон не успевает.", 24, 500, Style.SOFT); note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART; v.add_child(note)
	for q in [["Громкость звуков", "sound"], ["Громкость голосов", "voice"]]: v.add_child(Style.text(q[0], 24, 600, Style.SOFT)); var s := HSlider.new(); s.max_value = 1.0; s.step = 0.05; s.value = cfg.get_value("audio", q[1], 1.0); s.custom_minimum_size.y = 56; s.value_changed.connect(func(x): cfg.set_value("audio", q[1], x); cfg.save("user://dushanbe.cfg"); Quality.sound(cfg)); v.add_child(s)
	v.add_child(HSeparator.new()); var c := Style.text("Карта: © участники OpenStreetMap (ODbL), Overture Maps. Рельеф: Copernicus DEM GLO-30. Люди: Microsoft Rocketbox (MIT). Движения: CMU Mocap. Движок: Godot (MIT). Оформление фасадов, вывески и номера машин придуманы.", 20, 500, Style.SOFT); c.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART; v.add_child(c); v.add_child(Style.button("Назад", _main, true))

func _process(dt: float) -> void: t += dt; doll.rotation.y = PI + sin(t * 0.25) * 0.35
func _exit_tree() -> void: doll.queue_free(); cam.queue_free()
