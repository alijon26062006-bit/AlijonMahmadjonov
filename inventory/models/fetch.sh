#!/bin/sh
# Скачивает готовые модели чтения текста (PaddleOCR PP-OCRv6, Apache-2.0) строго указанных версий.
# Свои модели (поиск ценников и чтение цен) лежат рядом в репозитории.
set -eu
cd "$(dirname "$0")"
HF="${HF_MIRROR:-https://huggingface.co}"
get() { # репозиторий версия файл куда sha256
  if [ -f "$4" ] && echo "$5  $4" | sha256sum -c - >/dev/null 2>&1; then echo "есть: $4"; return; fi
  mkdir -p "$(dirname "$4")"
  echo "качаю: $4"
  curl -fL --retry 5 --retry-delay 5 -sS -o "$4.part" "$HF/$1/resolve/$2/$3"
  echo "$5  $4.part" | sha256sum -c - >/dev/null || { echo "Файл $4 не совпал с ожидаемым. Остановка." >&2; rm -f "$4.part"; exit 1; }
  mv "$4.part" "$4"
}
get PaddlePaddle/PP-OCRv6_tiny_det_onnx 2ba1506c0380b8f0b03dd142459aac66d4421f6c inference.onnx client/text_detector.onnx 193bab7a04fca699a6c82e6abb5b81bdb28177f0abd4062552b04908dafb19f8
get metrika-labs/PP-OCRv6_small_rec_cyrillic_onnx 38d4ce346f2308f392bda631ace4046ad977fb67 inference.onnx client/text_reader.onnx 2a65cb1e61be839195045783d6d85413374232cbaa7c9713a0c163c0ebf76e53
get PaddlePaddle/PP-OCRv6_medium_det_onnx 61323801669c338b7891481ec7bac61ce31b576a inference.onnx server_det.onnx eb13b44b25bb36f89528b68720af8a61d9cf381176107f465db1757b65d086e1
get metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx ec1ce04049f2ef20125e9d0b2f38177b2a87d79e inference.onnx server_rec.onnx 7783d40db0a9a09a6c8bdd35bc707132b1308d6ad03e03e5ec174b8c14ca0920
get metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx ec1ce04049f2ef20125e9d0b2f38177b2a87d79e inference.yml server_rec.yml a47360afa550306ae66dff3cfba14d703d47c87596a07fc683bf51c577ee9cf8
