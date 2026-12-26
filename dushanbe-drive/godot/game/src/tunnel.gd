extends Node
## Запасная дорога для сетей, где не проходит UDP: те же пакеты игры идут внутри обычного TCP-соединения.
## Телефон: игра ↔ UDP 127.0.0.1 ↔ эта труба ↔ TCP ↔ сервер. Сервер: TCP ↔ UDP 127.0.0.1 ↔ игра. Кадр: длина (2 байта) + пакет.
signal ready_to_use(port: int)
signal broken()
const LIMIT := 40 ## труб одновременно
const BIG := 4096 ## длиннее пакетов у игры не бывает
const QUEUE := 65536 ## при затыке лишние пакеты выбрасываем: важное игра пошлёт ещё раз

class Pipe:
	var tcp: StreamPeerTCP
	var udp := PacketPeerUDP.new()
	var got := PackedByteArray()
	var out := PackedByteArray()
	var last := Time.get_ticks_msec()
	func _init(t: StreamPeerTCP) -> void: tcp = t
	## true — труба жива
	func step() -> bool:
		tcp.poll()
		if tcp.get_status() != StreamPeerTCP.STATUS_CONNECTED: return false
		while udp.get_available_packet_count() > 0:
			var p := udp.get_packet()
			if not udp.is_socket_connected(): udp.set_dest_address(udp.get_packet_ip(), udp.get_packet_port())
			if p.is_empty() or p.size() > BIG or out.size() > QUEUE: continue
			var h := PackedByteArray([0, 0]); h.encode_u16(0, p.size()); out.append_array(h); out.append_array(p)
		if not out.is_empty():
			var r := tcp.put_partial_data(out)
			if r[0] != OK: return false
			if r[1] > 0: out = out.slice(r[1])
		var n := tcp.get_available_bytes()
		if n > 0:
			var r := tcp.get_partial_data(mini(n, QUEUE))
			if r[0] != OK: return false
			got.append_array(r[1]); last = Time.get_ticks_msec()
		var o := 0
		while got.size() - o >= 2:
			var k := got.decode_u16(o)
			if k == 0 or k > BIG: return false
			if got.size() - o < 2 + k: break
			udp.put_packet(got.slice(o + 2, o + 2 + k)); o += 2 + k
		if o > 0: got = got.slice(o)
		return Time.get_ticks_msec() - last < 30000
	func close() -> void: tcp.disconnect_from_host(); udp.close()

var _listen: TCPServer
var _game := 0
var _pipes: Array[Pipe] = []
var _dial: StreamPeerTCP
var _till := 0

func _ready() -> void: process_priority = -10

func serve(port: int) -> Error: _listen = TCPServer.new(); _game = port; return _listen.listen(port)

func dial(address: String, port: int) -> void:
	close(); _dial = StreamPeerTCP.new(); _till = Time.get_ticks_msec() + 9000
	if _dial.connect_to_host(address, port) != OK: _dial = null; broken.emit.call_deferred()

func close() -> void:
	for p in _pipes: p.close()
	_pipes.clear()
	if _dial: _dial.disconnect_from_host(); _dial = null

func _process(_dt: float) -> void: step()
func step() -> void:
	if _listen:
		while _listen.is_connection_available():
			var t := _listen.take_connection()
			if _pipes.size() >= LIMIT: t.disconnect_from_host(); continue
			t.set_no_delay(true); var p := Pipe.new(t); p.udp.connect_to_host("127.0.0.1", _game); _pipes.append(p)
	if _dial:
		_dial.poll(); var s := _dial.get_status()
		if s == StreamPeerTCP.STATUS_CONNECTED:
			_dial.set_no_delay(true); var p := Pipe.new(_dial); _dial = null; p.udp.bind(0, "127.0.0.1"); _pipes.append(p); ready_to_use.emit(p.udp.get_local_port())
		elif s != StreamPeerTCP.STATUS_CONNECTING or Time.get_ticks_msec() > _till: _dial.disconnect_from_host(); _dial = null; broken.emit()
	for i in range(_pipes.size() - 1, -1, -1):
		if not _pipes[i].step(): _pipes[i].close(); _pipes.remove_at(i)
