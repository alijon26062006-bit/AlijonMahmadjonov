class_name Finder extends Node
## Поиск игр в той же сети Wi-Fi: спрашиваем каждого соседа, отвечает только наша игра.
signal found(games: Dictionary)
var games := {}
var udp := PacketPeerUDP.new()
var wait := 0.0
var paused := false ## пока входим на сервер, соседей не спрашиваем
var next: Array[String] = []
func _ready() -> void: udp.set_broadcast_enabled(true); udp.bind(0)
func _process(dt: float) -> void:
	if paused: return
	wait -= dt; var q := "DUSHANBE?".to_utf8_buffer()
	if wait <= 0:
		wait = 6.0; next.clear(); next.append("127.0.0.1"); next.append("255.255.255.255")
		for f in IP.get_local_interfaces(): # только Wi-Fi и кабель: в мобильной сети и VPN такой опрос похож на атаку
			if not ["wl", "sw", "ap", "et", "en"].has(str(f.name).to_lower().left(2)) and OS.get_name() != "Windows": continue
			for a: String in f.addresses:
				if a.begins_with("192.168.") or a.begins_with("10.") or (a.begins_with("172.") and int(a.get_slice(".", 1)) in range(16, 32)): var head := a.substr(0, a.rfind(".") + 1); for i in range(1, 255): if head + str(i) != a: next.append(head + str(i))
		for k in games.keys(): if Time.get_ticks_msec() - games[k].seen > 15000: games.erase(k); found.emit(games)
	for i in mini(4, next.size()): udp.set_dest_address(next.pop_front(), Net.PORT + 1); udp.put_packet(q)
	while udp.get_available_packet_count() > 0:
		var d = JSON.parse_string(udp.get_packet().get_string_from_utf8()); var ip := udp.get_packet_ip()
		if d is Dictionary and d.get("game") == "dushanbe": d.seen = Time.get_ticks_msec(); games[ip] = d; found.emit(games)
