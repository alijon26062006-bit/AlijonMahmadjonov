class_name Voice extends Node
## Голос: микрофон → 16 кГц → IMA ADPCM (64 кбит/с) → сервер → те, кто рядом. Пакет: номер, свежие 40 мс и повтор предыдущих 40 мс — одиночная потеря не слышна.
const RATE := 16000
const FRAME := 640 ## 40 мс
const STEP: Array[int] = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]
const IDX: Array[int] = [-1, -1, -1, -1, 2, 4, 6, 8]
var net: Net
var on := false
var talking := false
var level := 0.0
var muted := {}
var problem := ""
var mic: AudioStreamPlayer
var cap: AudioEffectCapture
var acc := PackedFloat32Array()
var pos := 0.0
var hold := 0.0
var floor_ := 0.004
var idx := 0
var mouths := {} ## id → {p: AudioStreamPlayer3D, g: playback, wait}
var sent := 0
var heard := 0

func _ready() -> void:
	var b := AudioServer.bus_count; AudioServer.add_bus(b); AudioServer.set_bus_name(b, "Mic"); AudioServer.set_bus_mute(b, true); cap = AudioEffectCapture.new(); cap.buffer_length = 0.4; AudioServer.add_bus_effect(b, cap)
	var v := AudioServer.bus_count; AudioServer.add_bus(v); AudioServer.set_bus_name(v, "Voice"); var l := AudioEffectCompressor.new(); l.threshold = -16; l.ratio = 3; l.gain = 6; AudioServer.add_bus_effect(v, l)
	get_tree().on_request_permissions_result.connect(func(what, ok): if ok and what.ends_with("RECORD_AUDIO"): toggle(true))
	net.voice_in.connect(hear); net.player_out.connect(func(id): mouths.erase(id))

func toggle(want: bool) -> bool:
	problem = ""
	if want and OS.get_name() == "Android" and not "android.permission.RECORD_AUDIO" in OS.get_granted_permissions(): OS.request_permission("android.permission.RECORD_AUDIO"); problem = "Разрешите доступ к микрофону"; return false
	on = want
	if on and not mic: mic = AudioStreamPlayer.new(); mic.stream = AudioStreamMicrophone.new(); mic.bus = "Mic"; add_child(mic)
	if mic:
		if on: cap.clear_buffer(); mic.play()
		else: mic.stop(); talking = false; level = 0
	return on

func _process(dt: float) -> void:
	hold -= dt
	if on: _take(cap.get_buffer(cap.get_frames_available()), AudioServer.get_mix_rate())
	if hold <= 0: talking = false

func _take(raw: PackedVector2Array, rate: float) -> void: ## пересчёт в 16 кГц с усреднением
	if raw.is_empty(): return
	var k := rate / RATE; var n := raw.size(); var at := pos
	while at + k <= n:
		var i := int(at); var e := mini(int(at + k), n); var s := 0.0
		for q in range(i, maxi(e, i + 1)): s += raw[q].x + raw[q].y
		acc.append(s * 0.5 / maxi(1, e - i)); at += k
	pos = at - n
	while acc.size() >= FRAME: var f := acc.slice(0, FRAME); acc = acc.slice(FRAME); _frame(f)

func _frame(f: PackedFloat32Array) -> void:
	var e := 0.0
	for s in f: e += s * s
	e = sqrt(e / FRAME); level = lerpf(level, e, 0.5); floor_ = minf(maxf(floor_ * 1.004, 0.0015), maxf(e, 0.0015)) if e < floor_ * 3 else floor_ * 1.002
	if e > maxf(floor_ * 3.0, 0.006): hold = 0.45
	talking = hold > 0
	if talking: say(f)

var seq := 0
var prev := PackedByteArray()
var prev_t := 0.0
func say(f: PackedFloat32Array) -> void:
	seq = (seq + 1) & 255; var b := encode(f); var out := PackedByteArray([seq]); out.append_array(b)
	if net.now() - prev_t < 0.2: out.append_array(prev)
	prev = b; prev_t = net.now(); net.send_voice(out); sent += 1

func encode(f: PackedFloat32Array) -> PackedByteArray:
	var b := PackedByteArray(); b.resize(4 + FRAME / 2); var p := clampi(int(f[0] * 32767), -32768, 32767); var i := idx; b.encode_s16(0, p); b.encode_u8(2, i); b.encode_u8(3, 1); var lo := 0
	for n in FRAME:
		var d := clampi(int(f[n] * 32767), -32768, 32767) - p; var st := STEP[i]; var c := 0
		if d < 0: c = 8; d = -d
		var v := st >> 3
		if d >= st: c |= 4; d -= st; v += st
		if d >= st >> 1: c |= 2; d -= st >> 1; v += st >> 1
		if d >= st >> 2: c |= 1; v += st >> 2
		p = clampi(p - v if c & 8 else p + v, -32768, 32767); i = clampi(i + IDX[c & 7], 0, 88)
		if n & 1: b[4 + (n >> 1)] = lo | (c << 4)
		else: lo = c
	idx = i; return b

static func decode(b: PackedByteArray) -> PackedVector2Array:
	var out := PackedVector2Array()
	if b.size() < 5: return out
	var p := b.decode_s16(0); var i := clampi(b[2], 0, 88); out.resize((b.size() - 4) * 2); var o := 0
	for k in range(4, b.size()):
		for c in [b[k] & 15, b[k] >> 4]:
			var st := STEP[i]; var v := st >> 3
			if c & 4: v += st
			if c & 2: v += st >> 1
			if c & 1: v += st >> 2
			p = clampi(p - v if c & 8 else p + v, -32768, 32767); i = clampi(i + IDX[c & 7], 0, 88); var s := p / 32768.0; out[o] = Vector2(s, s); o += 1
	return out

func mouth(id: int, at: Node3D) -> void: ## голос звучит изо рта этого человека
	var g := AudioStreamGenerator.new(); g.mix_rate = RATE; g.buffer_length = 0.5; var p := AudioStreamPlayer3D.new(); p.stream = g; p.bus = "Voice"; p.unit_size = 5.0; p.max_distance = Net.HEAR; p.attenuation_model = AudioStreamPlayer3D.ATTENUATION_INVERSE_DISTANCE; p.position = Vector3(0, 1.6, 0); at.add_child(p); mouths[id] = {p = p, last = -9.0, queue = PackedVector2Array(), run = false}

func hear(id: int, data: PackedByteArray) -> void:
	if muted.get(id, false) or not id in mouths: return
	var m: Dictionary = mouths[id]
	if not is_instance_valid(m.p): return
	const ONE := 4 + FRAME / 2
	if data.size() != 1 + ONE and data.size() != 1 + ONE * 2: return
	var fresh: bool = net.now() - m.last > 0.3; var step: int = 1 if fresh else (data[0] - int(m.get("seq", data[0] - 1))) & 255
	if step == 0 or step > 128: return # повтор или опоздавший
	m.seq = data[0]; var s := PackedVector2Array(); heard += 1
	if step > 1 and data.size() > 1 + ONE: s = decode(data.slice(1 + ONE)); heard += 1
	s.append_array(decode(data.slice(1, 1 + ONE)))
	if fresh: m.queue = PackedVector2Array(); m.run = false
	m.last = net.now()
	if not m.run: # копим 80 мс, чтобы задержки сети не рвали речь
		m.queue.append_array(s)
		if m.queue.size() < FRAME * 2: return
		if not m.p.playing: m.p.play()
		m.run = true; s = m.queue
	var pb: AudioStreamGeneratorPlayback = m.p.get_stream_playback()
	if pb and pb.can_push_buffer(s.size()): pb.push_buffer(s)
func is_talking(id: int) -> bool: return id in mouths and net.now() - mouths[id].last < 0.3
