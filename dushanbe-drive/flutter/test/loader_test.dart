import 'package:dushanbe_drive/main.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _screen(ScreenState s, void Function(String) press) => MediaQuery(
      data: const MediaQueryData(size: Size(740, 360)),
      child: Directionality(textDirection: TextDirection.ltr, child: LoaderScreen(state: s, onPress: press)),
    );

void main() {
  testWidgets('кнопки отправляют нажатия', (t) async {
    t.view.physicalSize = const Size(740, 360);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    final pressed = <String>[];
    await t.pumpWidget(_screen(const ScreenState(title: 'Вышло обновление 1.0.1', note: '1 КБ.\nВы на мобильном интернете: оператор может списать трафик.', yes: 'Скачать', no: 'Играть без обновления'), pressed.add));
    await t.tap(find.text('Скачать'));
    await t.tap(find.text('Играть без обновления'));
    expect(pressed, ['yes', 'no']);
  });

  testWidgets('загрузка: полоса и строка, помещается и на узком экране', (t) async {
    t.view.physicalSize = const Size(568, 280);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    await t.pumpWidget(_screen(const ScreenState(title: 'Скачиваю', progress: 437, info: '43%  ·  осталось 31,2 МБ  ·  2,4 МБ/с', no: 'Пауза'), (_) {}));
    expect(find.text('Скачиваю'), findsOneWidget);
    expect(t.widget<FractionallySizedBox>(find.byType(FractionallySizedBox)).widthFactor, closeTo(.437, .001));
    expect(t.takeException(), isNull);
  });

  test('состояние из Java', () {
    final s = ScreenState.from({'title': 'Т', 'note': '', 'progress': 5});
    expect([s.title, s.progress, s.info, s.yes], ['Т', 5, null, null]);
  });
}
