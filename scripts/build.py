#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全工程をまとめて実行するエントリポイント。

実行例:
    python3 scripts/build.py            # 全工程を実行
    python3 scripts/build.py --skip-ocr # OCR をスキップ（pdftotext のみ）
    python3 scripts/build.py --rebuild-html # HTML 部分のみ再生成

注意事項:
  - OCR には日本語 traineddata が必要。/tmp/tessdata/jpn.traineddata を参照する。
    無い場合は scripts/setup_ocr.sh を実行して取得すること。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(args: list[str]) -> None:
    print(f"==> {' '.join(args)}")
    res = subprocess.run(args, cwd=str(ROOT))
    if res.returncode != 0:
        sys.exit(res.returncode)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--skip-scrape", action="store_true")
    p.add_argument("--skip-extract", action="store_true")
    p.add_argument("--skip-ocr", action="store_true")
    p.add_argument("--skip-classify", action="store_true")
    p.add_argument("--rebuild-html", action="store_true",
                   help="既存データから site/ のみ再生成する")
    p.add_argument("--ocr-workers", type=int, default=4)
    p.add_argument("--ocr-dpi", type=int, default=150)
    args = p.parse_args()

    if args.rebuild_html:
        run(["python3", "scripts/05_build_site.py"])
        return 0

    if not args.skip_scrape:
        run(["python3", "scripts/01_scrape.py"])
    if not args.skip_extract:
        run(["python3", "scripts/02_extract.py"])
    if not args.skip_ocr:
        run([
            "python3", "scripts/03_ocr.py",
            "--workers", str(args.ocr_workers),
            "--dpi", str(args.ocr_dpi),
            "--smallest-first",
        ])
        # 同一PDFをページ並列でも処理して、長時間かかるPDFも完了させる
        run([
            "python3", "scripts/03_ocr.py",
            "--workers", "1", "--page-workers", str(args.ocr_workers),
            "--dpi", str(args.ocr_dpi),
        ])
    if not args.skip_classify:
        run(["python3", "scripts/04_classify.py"])
    run(["python3", "scripts/05_build_site.py"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
