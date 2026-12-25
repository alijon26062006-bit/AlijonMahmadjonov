// Экран загрузки DUSHANBE DRIVE. Что показать, решает Java (MainActivity): он качает и проверяет файлы и открывает игру.
// Сюда приходит состояние, обратно уходят нажатия двух кнопок.
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

const _channel = MethodChannel('tj.dushanbedrive/screen');

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const LoaderApp());
}

/// Состояние экрана: заголовок, пояснение, полоса (0…1000), строка под ней и подписи кнопок. Чего нет, то null.
@immutable
class ScreenState {
  const ScreenState({this.title = '', this.note = '', this.progress, this.info, this.yes, this.no});
  factory ScreenState.from(Map<Object?, Object?> m) => ScreenState(title: m['title'] as String? ?? '', note: m['note'] as String? ?? '', progress: m['progress'] as int?, info: m['info'] as String?, yes: m['yes'] as String?, no: m['no'] as String?);
  final String title, note;
  final int? progress;
  final String? info, yes, no;
}

class LoaderApp extends StatefulWidget {
  const LoaderApp({super.key});
  @override
  State<LoaderApp> createState() => _LoaderAppState();
}

class _LoaderAppState extends State<LoaderApp> {
  ScreenState state = const ScreenState();
  Uint8List? poster;

  @override
  void initState() {
    super.initState();
    _channel.setMethodCallHandler((c) async {
      if (c.method == 'state' && mounted) setState(() => state = ScreenState.from(c.arguments as Map<Object?, Object?>));
    });
    _open();
  }

  Future<void> _open() async {
    final now = await _channel.invokeMapMethod<Object?, Object?>('hello');
    if (now != null && mounted) setState(() => state = ScreenState.from(now));
    final picture = await _channel.invokeMethod<Uint8List>('poster');
    if (picture != null && mounted) setState(() => poster = picture);
  }

  @override
  Widget build(BuildContext context) => WidgetsApp(
        color: const Color(0xFF0B0F16),
        debugShowCheckedModeBanner: false,
        title: 'DUSHANBE DRIVE',
        builder: (_, _) => LoaderScreen(state: state, poster: poster, onPress: (which) => _channel.invokeMethod<void>(which)),
      );
}

class LoaderScreen extends StatelessWidget {
  const LoaderScreen({super.key, required this.state, required this.onPress, this.poster});
  final ScreenState state;
  final Uint8List? poster;
  final void Function(String which) onPress;

  static const _white = Color(0xFFF2EFE8), _grey = Color(0xFFC8C8C4), _gold = Color(0xFFF2C230), _night = Color(0xFF080B11);
  static TextStyle _text(double size, Color color, double weight, {double height = 1.3, bool digits = false}) => TextStyle(
        fontFamily: 'Manrope', fontFamilyFallback: const ['ManropeCyr'], fontSize: size, color: color, height: height,
        fontWeight: FontWeight.values[(weight ~/ 100) - 1], fontVariations: [FontVariation('wght', weight)],
        fontFeatures: digits ? const [FontFeature.tabularFigures()] : null, decoration: TextDecoration.none,
      );

  @override
  Widget build(BuildContext context) {
    final box = MediaQuery.sizeOf(context), safe = MediaQuery.paddingOf(context), s = state;
    return ColoredBox(
      color: _night,
      child: Stack(fit: StackFit.expand, children: [
        if (poster != null) Image.memory(poster!, fit: BoxFit.cover, gaplessPlayback: true, excludeFromSemantics: true),
        const DecoratedBox(decoration: BoxDecoration(gradient: LinearGradient(colors: [Color(0xEB080B11), Color(0xBE080B11), Color(0x14080B11)]))),
        Align(
          alignment: Alignment.centerLeft,
          child: Padding(
            padding: EdgeInsets.only(left: (safe.left > 24 ? safe.left : 24) + 14, top: 12, bottom: 12),
            child: ConstrainedBox(
              constraints: BoxConstraints(maxWidth: (box.width * .56).clamp(240, 440)),
              child: SingleChildScrollView(
                child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                  const Text('DUSHANBE\nDRIVE', style: TextStyle(fontFamily: 'Unbounded', fontSize: 30, height: 1.05, color: _white, fontWeight: FontWeight.w800, fontVariations: [FontVariation('wght', 800)], decoration: TextDecoration.none)),
                  const SizedBox(height: 18),
                  Semantics(liveRegion: true, child: Text(s.title, style: _text(19, _white, 700))),
                  if (s.note.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4), child: Text(s.note, style: _text(14, _grey, 500))),
                  if (s.progress != null) Padding(padding: const EdgeInsets.only(top: 14), child: _Bar(value: s.progress! / 1000)),
                  if (s.info != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(s.info!, style: _text(13, _grey, 500, digits: true))),
                  if (s.yes != null || s.no != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 16),
                      child: Wrap(spacing: 10, runSpacing: 10, children: [
                        if (s.yes != null) _Button(label: s.yes!, main: true, onTap: () => onPress('yes')),
                        if (s.no != null) _Button(label: s.no!, main: false, onTap: () => onPress('no')),
                      ]),
                    ),
                ]),
              ),
            ),
          ),
        ),
      ]),
    );
  }
}

class _Bar extends StatelessWidget {
  const _Bar({required this.value});
  final double value;
  @override
  Widget build(BuildContext context) => Semantics(
        value: '${(value * 100).floor()}%',
        child: ClipRRect(
          borderRadius: BorderRadius.circular(3),
          child: SizedBox(
            height: 6,
            child: ColoredBox(
              color: const Color(0x3CFFFFFF),
              child: FractionallySizedBox(alignment: Alignment.centerLeft, widthFactor: value.clamp(0, 1), child: const ColoredBox(color: LoaderScreen._gold)),
            ),
          ),
        ),
      );
}

class _Button extends StatefulWidget {
  const _Button({required this.label, required this.main, required this.onTap});
  final String label;
  final bool main;
  final VoidCallback onTap;
  @override
  State<_Button> createState() => _ButtonState();
}

class _ButtonState extends State<_Button> {
  bool down = false;
  void _set(bool v) => setState(() => down = v);
  @override
  Widget build(BuildContext context) => Semantics(
        button: true,
        label: widget.label,
        excludeSemantics: true,
        onTap: widget.onTap,
        child: GestureDetector(
          onTapDown: (_) => _set(true),
          onTapUp: (_) => _set(false),
          onTapCancel: () => _set(false),
          onTap: widget.onTap,
          child: Container(
            constraints: const BoxConstraints(minHeight: 48),
            padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 12),
            decoration: BoxDecoration(
              color: widget.main ? (down ? const Color(0xFFD9D4C8) : LoaderScreen._white) : (down ? const Color(0x55FFFFFF) : const Color(0x28FFFFFF)),
              borderRadius: BorderRadius.circular(4),
              border: widget.main ? null : Border.all(color: const Color(0x5AFFFFFF)),
            ),
            child: Text(widget.label, style: LoaderScreen._text(16, widget.main ? const Color(0xFF10131A) : LoaderScreen._white, 700, height: 1.4)),
          ),
        ),
      );
}
