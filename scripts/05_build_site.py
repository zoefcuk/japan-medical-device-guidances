#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通知データを site/ 配下のHTMLとJSONにビルドする。

site/index.html       検索UI（単一ページ）
site/data.json        検索用の通知データ（タイトル・発出日・番号・カテゴリ・本文クレンジング済）
site/categories.json  カテゴリ定義
site/source_pages.json source_pages のラベル一覧
site/build_info.json  ビルド時刻、件数等のメタ情報
site/pdfs/<id>.pdf    原本PDFを同一オリジンで配信するための同梱コピー
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PDF_DIR = ROOT / "pdfs"
SITE_DIR = ROOT / "site"
SITE_PDF_DIR = SITE_DIR / "pdfs"
SITE_DIR.mkdir(parents=True, exist_ok=True)


SENTENCE_END = "。．？！?!」』）)】］"
PARA_HINT_PREFIX = re.compile(r"^[\s　]*(?:第[一二三四五六七八九十百千０-９0-9]+|[０-９0-9]+[\.．、）)]|"
                              r"[（(][０-９0-9一二三四五六七八九十]+[）)]|[ァ-ヾ][\.．、])")


def normalize_body_text(raw: str) -> str:
    """PDFから抽出した本文をブラウザ表示向けに整形する。"""
    if not raw:
        return ""
    text = raw.replace("\x0c", "\n").replace("　", " ")
    text = re.sub(r"[\x00-\x08\x0b\x0e-\x1f]", "", text)
    lines = [re.sub(r"[ \t]+", " ", ln).rstrip() for ln in text.splitlines()]

    paragraphs: list[list[str]] = [[]]
    last_blank = False
    for ln in lines:
        if not ln.strip():
            if not last_blank and paragraphs[-1]:
                paragraphs.append([])
            last_blank = True
            continue
        last_blank = False
        if not paragraphs[-1]:
            paragraphs[-1].append(ln.strip())
            continue
        prev = paragraphs[-1][-1]
        starts_para = bool(PARA_HINT_PREFIX.match(ln))
        ends_sentence = prev and prev[-1] in SENTENCE_END
        if starts_para or ends_sentence:
            paragraphs.append([ln.strip()])
        else:
            if prev and re.search(r"[A-Za-z0-9)\]]$", prev) and re.match(r"[A-Za-z0-9(\[]", ln):
                paragraphs[-1].append(" " + ln.strip())
            else:
                paragraphs[-1].append(ln.strip())

    out_paragraphs = ["".join(p) for p in paragraphs if p]
    out = "\n\n".join(re.sub(r" {2,}", " ", p).strip() for p in out_paragraphs if p)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out


def md5(p: Path) -> str:
    h = hashlib.md5()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def bundle_pdfs(notices: list[dict]) -> dict[str, str]:
    """PDFを site/pdfs/ にコピー（重複は共有）。
    返り値: notice_id -> 相対パス（site/ からの相対）
    """
    SITE_PDF_DIR.mkdir(parents=True, exist_ok=True)
    rel_path: dict[str, str] = {}
    md5_to_filename: dict[str, str] = {}

    # 既存の site/pdfs/ をいったんスキャン
    for existing in SITE_PDF_DIR.glob("*.pdf"):
        try:
            md5_to_filename[md5(existing)] = existing.name
        except Exception:
            pass

    skipped = 0
    copied = 0
    deduped = 0
    for n in notices:
        nid = n["id"]
        src = PDF_DIR / f"{nid}.pdf"
        if not src.exists():
            skipped += 1
            continue
        h = md5(src)
        if h in md5_to_filename:
            # 既にコピー済の同内容PDFがある場合はそのファイル名を共有
            rel_path[nid] = f"pdfs/{md5_to_filename[h]}"
            deduped += 1
        else:
            target = SITE_PDF_DIR / f"{nid}.pdf"
            shutil.copy2(src, target)
            md5_to_filename[h] = target.name
            rel_path[nid] = f"pdfs/{target.name}"
            copied += 1

    print(f"PDF同梱: 新規コピー={copied} / 既存共有={deduped} / 元ファイル無し={skipped}")
    return rel_path


def main() -> int:
    src = DATA_DIR / "notices_with_text.json"
    cats_path = DATA_DIR / "categories.json"
    with src.open(encoding="utf-8") as f:
        notices = json.load(f)
    with cats_path.open(encoding="utf-8") as f:
        categories = json.load(f)

    rel_path = bundle_pdfs(notices)

    slim: list[dict] = []
    source_labels: dict[str, int] = {}
    for n in notices:
        body = normalize_body_text(n.get("body_text", ""))
        sp = n.get("source_pages", [])
        for s in sp:
            source_labels[s["label"]] = source_labels.get(s["label"], 0) + 1
        slim.append({
            "id": n["id"],
            "title": (n.get("title", "") or "").strip(),
            "issued_date": n.get("issued_date", ""),
            "number": (n.get("number", "") or "").strip(),
            "pdf_url": n.get("pdf_url", ""),
            "pdf_local": rel_path.get(n["id"], ""),
            "english_pdf_url": n.get("english_pdf_url", ""),
            "categories": n.get("categories", []),
            "source_pages": sp,
            "body_text": body,
        })

    (SITE_DIR / "data.json").write_text(
        json.dumps(slim, ensure_ascii=False), encoding="utf-8"
    )
    (SITE_DIR / "categories.json").write_text(
        json.dumps(categories, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (SITE_DIR / "source_pages.json").write_text(
        json.dumps(source_labels, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (SITE_DIR / "build_info.json").write_text(
        json.dumps({
            "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "notice_count": len(slim),
            "category_count": len(categories),
            "source_page_count": len(source_labels),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    template = ROOT / "scripts" / "templates" / "index.html"
    if template.exists():
        shutil.copy(template, SITE_DIR / "index.html")
        print(f"index.html を配置: {SITE_DIR/'index.html'}")
    else:
        print("WARN: scripts/templates/index.html が存在しません", file=sys.stderr)

    print(f"data.json     : {len(slim)}件")
    print(f"categories    : {len(categories)} カテゴリ")
    print(f"source_pages  : {len(source_labels)} ページ")
    print(f"出力ディレクトリ: {SITE_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
