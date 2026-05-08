#!/usr/bin/env bash
# tesseract 用の日本語 traineddata を取得する。
# /tmp/tessdata に jpn.traineddata を配置する（再起動毎にダウンロードが必要な環境向け）。

set -euo pipefail

TESSDATA_DIR="${TESSDATA_PREFIX:-/tmp/tessdata}"
mkdir -p "${TESSDATA_DIR}"

if [[ ! -f "${TESSDATA_DIR}/jpn.traineddata" ]]; then
  echo "Downloading jpn.traineddata to ${TESSDATA_DIR}/"
  curl -sSL -o "${TESSDATA_DIR}/jpn.traineddata" \
    "https://github.com/tesseract-ocr/tessdata_fast/raw/main/jpn.traineddata"
fi

export TESSDATA_PREFIX="${TESSDATA_DIR}"
echo "TESSDATA_PREFIX=${TESSDATA_PREFIX}"
tesseract --list-langs
