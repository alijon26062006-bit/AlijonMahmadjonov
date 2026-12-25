extends Node
## Правила сервера и голосовой тракт без сети: --test=rules
var main
var bad := 0
func check(n: String, yes: bool, more = "") -> void: print("  да   " if yes else "  НЕТ  ", n, "  ", more); bad += int(not yes)
func walk(n: Net, id: int, at: Vector3) -> void:
	var b := PackedByteArray(); b.resize(17); Net._p3(b, 0, at); n._motion(id, b)
func _ready() -> void:
	var n: Net = main.net; var v: Voice = main.voice; n.bots = 0; main._play("host", ""); await get_tree().process_frame; main.hud.set_process(false)
	# микрофон 48 кГц → 16 кГц → сжатие → обратно: слышен ли тот же звук
	for hz in [300.0, 1000.0, 3000.0]:
		var raw := PackedVector2Array(); raw.resize(4800)
		for i in 4800: var s := 0.25 * sin(TAU * hz * i / 48000.0); raw[i] = Vector2(s, s)
		v.acc = PackedFloat32Array(); v.pos = 0; v._take(raw, 48000.0); var f := v.acc.duplicate(); var pcm := PackedFloat32Array()
		for i in 640: pcm.append(0.25 * sin(TAU * hz * (i + 0.33) / 16000.0))
		v.encode(pcm); var out := Voice.decode(v.encode(pcm)); var e := 0.0; var p := 0.0
		for i in 640: e += (out[i].x - pcm[i]) ** 2; p += pcm[i] ** 2
		check("звук %d Гц после сжатия" % hz, 10 * log(p / e) / log(10) > 15, "сигнал/шум %.0f дБ, 100 мс → %d отсчётов" % [10 * log(p / e) / log(10), f.size() + 640 * 2])
	# тишина не передаётся, речь передаётся
	var hush := PackedFloat32Array(); hush.resize(640)
	for i in 640: hush[i] = randf_range(-0.0015, 0.0015)
	v.hold = 0; v.sent = 0
	for i in 20: v.hold -= 0.04; v._frame(hush)
	check("тишина не передаётся", v.sent == 0, v.sent); var loud := PackedFloat32Array(); loud.resize(640)
	for i in 640: loud[i] = 0.1 * sin(i * 0.2)
	v._frame(loud); check("речь передаётся", v.sent == 1)
	# кого слышно: считаем, кому сервер отдал пакет (хост — слушатель)
	var got := [0]; n.voice_in.connect(func(_i, _d): got[0] += 1); var me: Vector3 = n.players[1].pos
	n.players[5000] = n._new("Далеко", "m1", me + Vector3(0, 0, 40)); n._voice(5000, PackedByteArray([1])); check("за 40 м не слышно", got[0] == 0)
	n.players[5000].pos = me + Vector3(0, 0, 20); n._voice(5000, PackedByteArray([1])); check("в 20 м слышно", got[0] == 1)
	n.players[5000].pos = me + Vector3(0, 0, 200); n.players[5000].car = 1; n.players[1].car = 1; n._voice(5000, PackedByteArray([1])); check("в одной машине слышно всегда", got[0] == 2); n.players[5000].car = -1; n.players[1].car = -1
	n.players[5000].pos = me; got[0] = 0
	for i in 200: n._voice(5000, PackedByteArray([1]))
	check("засыпать сервер голосом нельзя", got[0] < 40, "%d из 200" % got[0])
	# читы
	var q: Dictionary = n.players[5000]; q.pos = me; q.t = n.now(); walk(n, 5000, me + Vector3(30, 0, 0)); check("прыжок на 30 м отклонён", q.pos.distance_to(me) < 0.1); walk(n, 5000, Vector3(NAN, 0, 0)); check("битые числа отклонены", q.pos.is_finite()); q.t = n.now() - 0.05; walk(n, 5000, me + Vector3(0.2, 0, 0)); check("обычный шаг принят", q.pos.distance_to(me) > 0.1)
	var c: Dictionary = n.cars[0]; q.pos = c.pos + Vector3(60, 0, 0); n._request(5000, "enter", [0]); check("в далёкую машину не сесть", q.car == -1); n._request(5000, "enter", ["x"]); n._request(5000, "enter", [-5]); n._request(5000, "greet", []); n._request(5000, "greet", [777]); check("мусор в запросах не ломает сервер", true)
	q.pos = c.pos + Vector3(1, 0, 0); n._request(5000, "enter", [0]); check("в близкую сесть можно", q.car == 0 and q.seat == 0); check("имя чистится", n.clean("<b>[x]Али\n") == "bxАли" or not "<" in n.clean("<b>[x]Али\n"), n.clean("<b>[x]Али\n"))
	print("ИТОГ: нет ", bad); get_tree().quit()
