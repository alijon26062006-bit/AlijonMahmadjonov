# DUSHANBE DRIVE на Flutter (Android)

Это основная сборка APK. На Flutter сделан экран загрузки: проверка файлов, скачивание, обновления, ошибки, кнопки. Сама игра осталась на Three.js и открывается внутри приложения: на Flutter нет готового 3D-движка для такого города, и переписывание было бы новой игрой.

| Что | Где |
|---|---|
| Экран загрузки | `lib/main.dart` |
| Связь экрана с Java | `android/app/src/main/java/…/Panel.java` |
| Загрузчик, проверка подписи и файлов, окно игры, микрофон | общие с `../android/app/src/main/java` |
| Код игры внутри APK | `../android/app/src/main/assets/core`, создаёт `../android/tools/pack.mjs` |
| Адрес загрузки и открытый ключ | `../android/shared.properties` |

`../android` собирает то же приложение без Flutter: 1,2 МБ вместо 14. Идентификатор и подпись одинаковые, поэтому версии ставятся поверх друг друга. Пока игра идёт, Flutter выключен и память не занимает.

## Собрать
Нужны Flutter 3.50+, JDK 17+, Android SDK (platform 36), Node.js 20+.
```
cd ../android/tools && npm install && DD_SIGN_KEY=/путь/manifest-key.pem node pack.mjs --v 1   # код игры → в APK
cd ../../flutter && flutter pub get && flutter analyze && flutter test
flutter build apk --release --target-platform android-arm,android-arm64 --android-project-arg ddKeys=/путь/keystore.properties
flutter build appbundle --release --android-project-arg ddKeys=/путь/keystore.properties        # для Google Play
```
Готовый файл: `build/app/outputs/flutter-apk/app-release.apk`. Проверочная сборка (`./gradlew :app:assembleCheck` в `android/`) кладёт свой файл под этим же именем, поэтому перед раздачей пересоберите релиз и проверьте: `aapt2 dump badging app-release.apk`.

Номер версии — в `pubspec.yaml` (`1.0.1+2`): второе число увеличивайте для каждой сборки в магазин.
