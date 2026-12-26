#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
pio="${PIO_BIN:-.venv-build/bin/pio}"
python="${ESP_PYTHON:-.venv-build/bin/python}"
fonts="${TOKI_PYTHON:-$python}"
"$fonts" tools/font.py "$@"
"$pio" run -e toki
mkdir -p dist
b=.pio/build/toki
"$python" -m esptool --chip esp32s3 merge_bin -o dist/Toki-S3.bin --flash_size 16MB \
 0x0 "$b/bootloader.bin" 0x8000 "$b/partitions.bin" \
 0xe000 "${PLATFORMIO_CORE_DIR:-$HOME/.platformio}/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin" \
 0x10000 "$b/firmware.bin"
(cd dist && shasum -a 256 Toki-S3.bin > SHA256)
