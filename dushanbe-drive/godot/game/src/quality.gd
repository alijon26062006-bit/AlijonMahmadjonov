class_name Quality
## Чёткость и тени под силу телефона
static var level := 2
static var auto := true
static var slow := 0.0
static var good := 0.0
static func apply(l: int, w: World) -> void:
	auto = l < 0; level = l if l >= 0 else (1 if OS.get_name() == "Android" else 2); setup(w)
static func setup(w: World) -> void:
	var v := w.get_viewport(); if not v: return
	var h := float(maxi(DisplayServer.window_get_size().y, 1)); var lines: float = [720.0, 900.0, 1080.0][level]
	v.scaling_3d_scale = clampf(lines / h, 0.4, 1.0); v.scaling_3d_mode = Viewport.SCALING_3D_MODE_BILINEAR; # FSR в мобильном рендере нет
	v.msaa_3d = Viewport.MSAA_2X if level < 2 else Viewport.MSAA_4X; v.mesh_lod_threshold = [3.0, 1.6, 1.0][level]
	w.sun.directional_shadow_max_distance = [55.0, 85.0, 130.0][level]; w.sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS if level < 2 else DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS; w.env.glow_enabled = level > 0; RenderingServer.directional_shadow_atlas_set_size([1536, 2048, 4096][level], true)
	if w.lawn: w.lawn.visible = level > 0; w.lawn.multimesh.visible_instance_count = [0, 5000, 9000][level]
static func watch(fps: float, dt: float, w: World) -> void: ## раз в несколько секунд решает, хватает ли скорости
	if not auto: return
	slow = slow + dt if fps < 48 else maxf(0, slow - dt * 2)
	if slow > 4.0 and level > 0: level -= 1; slow = 0; setup(w)
	elif slow > 4.0 and w.get_viewport().scaling_3d_scale > 0.45: w.get_viewport().scaling_3d_scale *= 0.88; slow = 0
static func sound(cfg: ConfigFile) -> void:
	AudioServer.set_bus_volume_db(0, linear_to_db(maxf(cfg.get_value("audio", "sound", 1.0), 0.0001))); var b := AudioServer.get_bus_index("Voice"); if b > 0: AudioServer.set_bus_volume_db(b, linear_to_db(maxf(cfg.get_value("audio", "voice", 1.0), 0.0001)))
