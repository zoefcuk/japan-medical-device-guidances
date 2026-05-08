#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通知データを site/ 配下のHTMLとJSONにビルドする。

site/index.html  検索UI（単一ページ）
site/data.json   通知データ（タイトル・発出日・番号・カテゴリ・本文）
site/categories.json カテゴリ定義
site/build_info.json ビルド時刻、件数等のメタ情報

GitHub Pages で公開するときは site/ ディレクトリの内容を公開ブランチに置く。
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SITE_DIR = ROOT / "site"
SITE_DIR.mkdir(parents=True, exist_ok=True)


def main() -> int:
    src = DATA_DIR / "notices_with_text.json"
    cats_path = DATA_DIR / "categories.json"
    with src.open(encoding="utf-8") as f:
        notices = json.load(f)
    with cats_path.open(encoding="utf-8") as f:
        categories = json.load(f)

    # サイト用にスリム化したオブジェクトを書き出す（raw_text、extract_engine 等は除外）
    slim = []
    for n in notices:
        slim.append({
            "id": n["id"],
            "title": n.get("title", ""),
            "issued_date": n.get("issued_date", ""),
            "number": n.get("number", ""),
            "pdf_url": n.get("pdf_url", ""),
            "english_pdf_url": n.get("english_pdf_url", ""),
            "categories": n.get("categories", []),
            "body_text": n.get("body_text", ""),
        })

    (SITE_DIR / "data.json").write_text(
        json.dumps(slim, ensure_ascii=False), encoding="utf-8"
    )
    (SITE_DIR / "categories.json").write_text(
        json.dumps(categories, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (SITE_DIR / "build_info.json").write_text(
        json.dumps({
            "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "notice_count": len(slim),
            "category_count": len(categories),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # index.html はテンプレートを scripts/templates/index.html から site/ にコピー
    template = ROOT / "scripts" / "templates" / "index.html"
    if template.exists():
        shutil.copy(template, SITE_DIR / "index.html")
        print(f"index.html を配置: {SITE_DIR/'index.html'}")
    else:
        print("WARN: scripts/templates/index.html が存在しません", file=sys.stderr)

    print(f"data.json   : {len(slim)}件")
    print(f"categories  : {len(categories)}カテゴリ")
    print(f"出力ディレクトリ: {SITE_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
