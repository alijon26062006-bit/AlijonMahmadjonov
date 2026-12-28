# Чужие модели, данные и шрифты

| Что | Откуда | Лицензия |
|---|---|---|
| Поиск текста и общее чтение | [PaddleOCR PP-OCRv6](https://github.com/PaddlePaddle/PaddleOCR), кириллица: [metrika-labs](https://huggingface.co/metrika-labs) | Apache-2.0 |
| Снимки для поиска ценников | [openfoodfacts/price-tag-detection](https://huggingface.co/datasets/openfoodfacts/price-tag-detection), Open Food Facts | CC-BY-SA 4.0 |
| Снимки ценников с ценами для чтения | [openfoodfacts/price-tag-extraction](https://huggingface.co/datasets/openfoodfacts/price-tag-extraction), Open Food Facts | в карточке набора не указана; фотографии Open Food Facts публикуются под CC-BY-SA |
| Снимки для поиска ценников | [D-Shatnev/price-tag-detection](https://huggingface.co/datasets/D-Shatnev/price-tag-detection) | CC-BY 4.0 |
| Рукописные цифры | [MNIST](https://yann.lecun.com/exdb/mnist/) | CC-BY-SA 3.0 |
| Рукописные цифры | [EMNIST](https://www.nist.gov/itl/products-and-services/emnist-dataset), NIST | открытые данные NIST |
| Основа поиска ценников | MobileNetV3, torchvision | BSD-3-Clause |
| Шрифты интерфейса | Golos Text, Sofia Sans Extra Condensed | OFL 1.1 |
| Шрифт отчётов | DejaVu Sans | свободная лицензия Bitstream Vera |

`models/client/tag_detector.onnx`, `price_reader.onnx` и `hand_reader.onnx` обучены здесь на перечисленных данных и на нарисованных ценниках. Исходные снимки изменены: обрезаны, уменьшены, искажены для обучения.
