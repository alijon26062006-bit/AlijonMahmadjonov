class_name Style
## Вид меню и надписей
const GOLD := Color("f2b84b"); const INK := Color(0.055, 0.07, 0.09, 0.82); const SOFT := Color(1, 1, 1, 0.68)
static var fonts := {}
static func font(weight := 500) -> Font:
	if weight in fonts: return fonts[weight]
	var set_: Array[Font] = []
	for n in ["latin", "cyrillic", "cyrillic-ext", "latin-ext"]: var v := FontVariation.new(); v.base_font = load("res://font/manrope-%s.woff2" % n); v.variation_opentype = {TextServerManager.get_primary_interface().name_to_tag("wght"): weight}; set_.append(v)
	var f: FontVariation = set_[0]; f.fallbacks = [set_[1], set_[2], set_[3]]; fonts[weight] = f; return f
static func box(c: Color, r := 18, pad := 18.0, edge := Color.TRANSPARENT) -> StyleBoxFlat:
	var s := StyleBoxFlat.new(); s.bg_color = c; s.set_corner_radius_all(r); s.content_margin_left = pad * 1.3; s.content_margin_right = pad * 1.3; s.content_margin_top = pad * 0.7; s.content_margin_bottom = pad * 0.7; s.corner_detail = 10
	if edge.a > 0: s.border_color = edge; s.set_border_width_all(2)
	return s
static func theme() -> Theme:
	var t := Theme.new(); t.default_font = font(500); t.default_font_size = 30
	for k in [["normal", Color(1, 1, 1, 0.1)], ["hover", Color(1, 1, 1, 0.16)], ["pressed", Color(1, 1, 1, 0.26)], ["disabled", Color(1, 1, 1, 0.05)]]: t.set_stylebox(k[0], "Button", box(k[1]))
	t.set_stylebox("focus", "Button", StyleBoxEmpty.new()); t.set_color("font_color", "Button", Color.WHITE); t.set_font("font", "Button", font(650)); t.set_stylebox("normal", "LineEdit", box(Color(0, 0, 0, 0.35), 18, 18, Color(1, 1, 1, 0.18))); t.set_stylebox("focus", "LineEdit", box(Color(0, 0, 0, 0.35), 18, 18, GOLD)); t.set_stylebox("panel", "PanelContainer", box(INK, 28, 30)); return t
static func text(s: String, size := 30, weight := 500, c := Color.WHITE) -> Label: var l := Label.new(); l.text = s; l.add_theme_font_override("font", font(weight)); l.add_theme_font_size_override("font_size", size); l.add_theme_color_override("font_color", c); return l
static func button(s: String, f: Callable, main := false) -> Button:
	var b := Button.new(); b.text = s; b.custom_minimum_size.y = 78; b.focus_mode = Control.FOCUS_NONE; b.pressed.connect(f)
	if main: b.add_theme_stylebox_override("normal", box(GOLD)); b.add_theme_stylebox_override("hover", box(GOLD.lightened(0.12))); b.add_theme_stylebox_override("pressed", box(GOLD.darkened(0.15))); for k in ["font_color", "font_hover_color", "font_pressed_color"]: b.add_theme_color_override(k, Color(0.1, 0.08, 0.03))
	return b
