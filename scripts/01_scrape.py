#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PMDA医療機器関連通知ページ及び関連サブページを巡回し、通知一覧を抽出する。

対象:
  - メインページ: /review-services/drug-reviews/about-reviews/devices/0039.html
  - 「こちら」リンク等で誘導されるサブページ群（プログラム関係、添付文書、QMS、外国製造業
    者、信頼性保証関係 等）

各通知について次を取得する。
    - タイトル        ：「」で囲まれた本文
    - 発出日          ：YYYY年（元号X年）M月D日 形式
    - 番号            ：日付の後ろに続く 薬機発XXX 等の番号（複数ある場合は連結）
    - PDF URL（本文） ：通知本体のPDF
    - PDF URL（英語） ：「English Version」のリンク
    - source_pages    ：その通知が掲載されているページ（複数ありうる）

既存の data/notices.json があれば、PDF URL をキーとしてIDを引き継ぐ。

出力:
  data/notices.json   通知メタデータ一覧
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

BASE = "https://www.pmda.go.jp"
MAIN_PAGE = f"{BASE}/review-services/drug-reviews/about-reviews/devices/0039.html"

# 巡回対象ページ。 (ラベル, URL) のペア。
# ラベルは UI 上の「掲載ページ」フィルタ等で使う。
PAGES: list[tuple[str, str]] = [
    ("メインページ", MAIN_PAGE),
    ("条件付承認制度", f"{BASE}/review-services/drug-reviews/about-reviews/devices/0042.html"),
    ("再製造単回使用医療機器", f"{BASE}/review-services/drug-reviews/about-reviews/devices/0044.html"),
    ("臨床試験データ提出範囲", f"{BASE}/review-services/drug-reviews/about-reviews/devices/0045.html"),
    ("一部変更・軽微変更", f"{BASE}/review-services/drug-reviews/about-reviews/devices/0043.html"),
    ("プログラム医療機器", f"{BASE}/review-services/drug-reviews/about-reviews/devices/0053.html"),
    ("QMS適合性調査", f"{BASE}/review-services/gmp-qms-gctp/qms/0003.html"),
    ("非臨床試験(信頼性)", f"{BASE}/review-services/inspections/devices/0004.html"),
    ("GCP(医療機器)", f"{BASE}/review-services/inspections/devices/0006.html"),
    ("GPSP(医療機器)", f"{BASE}/review-services/inspections/devices/0008.html"),
    ("GLP施設調査", f"{BASE}/review-services/inspections/drugs/0009.html"),
    ("添付文書", f"{BASE}/safety/consultation-for-mah/0002.html"),
    ("外国製造業者の登録", f"{BASE}/review-services/drug-reviews/foreign-mfr/0010.html"),
    ("誤接続防止コネクタ", f"{BASE}/safety/info-services/medical-safety-info/0185.html"),
]

DATE_RE = re.compile(
    r"(?P<year>\d{4})\s*年?\s*(?:（[^）]*）)?\s*(?P<month>\d{1,2})月(?P<day>\d{1,2})日"
)
SIZE_RE = re.compile(r"\[[\d.]+\s*(?:K|M|G)?B\]")
TITLE_RE = re.compile(r"「(?P<title>.+?)」", re.DOTALL)
LEAD_NUM_RE = re.compile(r"^[（(]\s*\d+\s*[)）]\s*")
LEAD_BULLET_RE = re.compile(r"^[・\-－・\d\.]+\s*")
ENGLISH_TAIL_RE = re.compile(r"[／/]\s*English[^／/]*$", re.IGNORECASE)


def parse_combined_text(text: str) -> dict:
    """通知テキスト1件分を分解し title / issued_date / number を返す。"""
    raw = re.sub(r"\s+", " ", text).strip()
    cleaned = LEAD_NUM_RE.sub("", raw)
    cleaned = SIZE_RE.sub("", cleaned).strip()
    cleaned = ENGLISH_TAIL_RE.sub("", cleaned).strip()

    title = ""
    rest = cleaned
    m = TITLE_RE.search(cleaned)
    if m:
        title = m.group("title").strip()
        rest = (cleaned[: m.start()] + " " + cleaned[m.end():]).strip()

    issued_date = ""
    number = ""
    d = DATE_RE.search(rest)
    if d:
        issued_date = "{:04d}-{:02d}-{:02d}".format(
            int(d.group("year")), int(d.group("month")), int(d.group("day"))
        )
        before = rest[: d.start()].strip(" 　／/、,。.")
        after = rest[d.end():].strip(" 　／/、,。.")
        # 番号は通常「日付の後ろ」に書かれているが、表形式で日付の前にある場合もある
        if after:
            number = re.sub(r"\s+", " ", after).strip()
        elif before:
            number = re.sub(r"\s+", " ", before).strip()

    if not title:
        # タイトル未取得時のフォールバック：日付より前部分を使う
        if d:
            title = rest[: d.start()].strip(" 　／/、,。.")
        else:
            title = LEAD_BULLET_RE.sub("", cleaned).strip(" 　／/、,。.")

    return {"title": title, "issued_date": issued_date, "number": number, "raw_text": raw}


def collect_from_page(url: str, label: str, sess: requests.Session) -> list[dict]:
    """1つのページから通知エントリを抽出する。"""
    r = sess.get(url, timeout=30)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")

    # PDFリンクを「コンテキスト単位」でグルーピングする。
    # コンテキスト = 表の行（tr）, 又は li 内, 又は li が無ければ p / 親div
    contexts: dict[str, dict] = {}
    # キーは PDF URL。値は { 'main': anchor, 'en': anchor or None, 'texts': [str,...] }

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not href.lower().endswith(".pdf"):
            continue
        full = urljoin(url, href)
        if not full.startswith("https://www.pmda.go.jp/"):
            continue
        is_en = "English" in a.get_text(" ", strip=True)

        # コンテキスト確定
        ctx_node = a.find_parent(["tr", "li"])
        if ctx_node is None:
            # 見出し近傍を擬似コンテキストとする：直前の <p> 等
            ctx_node = a.find_parent(["p", "div"]) or a

        ctx_text = ctx_node.get_text(" ", strip=True)

        if is_en:
            # 直前の本体PDFに英語版を紐付ける（同一contextに本体PDFがある想定）
            # 本体PDFが既に登録済みの場合のみ english_pdf_url を付与
            for c in contexts.values():
                if c["context_node"] is ctx_node:
                    c["english_pdf_url"] = full
                    break
            continue

        if full in contexts:
            # 同一PDF URLが複数登場する場合は、テキストを補完するに留める
            contexts[full]["raw_text_pieces"].append(ctx_text)
            continue

        contexts[full] = {
            "pdf_url": full,
            "pdf_filename": os.path.basename(href),
            "english_pdf_url": "",
            "context_node": ctx_node,
            "raw_text_pieces": [ctx_text],
        }

    notices: list[dict] = []
    for full, c in contexts.items():
        combined = " ".join(c["raw_text_pieces"])
        meta = parse_combined_text(combined)
        meta["pdf_url"] = c["pdf_url"]
        meta["pdf_filename"] = c["pdf_filename"]
        if c["english_pdf_url"]:
            meta["english_pdf_url"] = c["english_pdf_url"]
        meta["source_pages"] = [{"label": label, "url": url}]
        notices.append(meta)
    return notices


def merge_notices(all_notices: list[dict]) -> list[dict]:
    """同じ PDF URL の通知を1件にまとめ、source_pages を結合する。"""
    by_url: dict[str, dict] = {}
    for n in all_notices:
        url = n["pdf_url"]
        if url not in by_url:
            by_url[url] = dict(n)
            continue
        existing = by_url[url]
        # source_pages を追加
        urls = {p["url"] for p in existing.get("source_pages", [])}
        for p in n.get("source_pages", []):
            if p["url"] not in urls:
                existing.setdefault("source_pages", []).append(p)
                urls.add(p["url"])
        # 不足フィールドの補完
        for k in ("title", "issued_date", "number"):
            if not existing.get(k) and n.get(k):
                existing[k] = n[k]
        if not existing.get("english_pdf_url") and n.get("english_pdf_url"):
            existing["english_pdf_url"] = n["english_pdf_url"]
    return list(by_url.values())


def assign_ids(notices: list[dict], existing_ids_by_url: dict[str, str]) -> None:
    """既存IDを再利用しつつ、新規分には連番でIDを割り当てる。"""
    used = set(existing_ids_by_url.values())
    next_no = 1
    if used:
        nums = [int(i[1:]) for i in used if i.startswith("N") and i[1:].isdigit()]
        if nums:
            next_no = max(nums) + 1

    # 既存IDの先付け
    for n in notices:
        if n["pdf_url"] in existing_ids_by_url:
            n["id"] = existing_ids_by_url[n["pdf_url"]]

    # 残りに発出日順で割り当て
    remaining = [n for n in notices if "id" not in n]
    remaining.sort(key=lambda x: (x.get("issued_date") or "9999-99-99",
                                   x.get("pdf_filename", "")))
    for n in remaining:
        n["id"] = f"N{next_no:04d}"
        next_no += 1


def main() -> int:
    # 既存IDの取り込み
    existing_ids: dict[str, str] = {}
    src_existing = DATA_DIR / "notices.json"
    if src_existing.exists():
        try:
            with src_existing.open(encoding="utf-8") as f:
                old = json.load(f)
            for n in old:
                if n.get("id") and n.get("pdf_url"):
                    existing_ids[n["pdf_url"]] = n["id"]
        except Exception:
            pass

    sess = requests.Session()
    sess.headers.update({"User-Agent": "Mozilla/5.0 (PMDA-DB-Builder)"})

    all_collected: list[dict] = []
    for label, url in PAGES:
        print(f"-> {label}: {url}")
        try:
            collected = collect_from_page(url, label, sess)
            print(f"   {len(collected)} 件")
            all_collected.extend(collected)
        except Exception as e:  # noqa: BLE001
            print(f"   失敗: {e}", file=sys.stderr)

    notices = merge_notices(all_collected)
    assign_ids(notices, existing_ids)

    # 出力前の整理：source_pages はラベルでソート
    for n in notices:
        n["source_pages"].sort(key=lambda p: p["label"])

    # 発出日（昇順）→ ID で並び替え
    notices.sort(key=lambda n: (n.get("issued_date") or "9999-99-99", n.get("id")))

    out_path = DATA_DIR / "notices.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(notices, f, ensure_ascii=False, indent=2)

    no_date = sum(1 for n in notices if not n.get("issued_date"))
    no_number = sum(1 for n in notices if not n.get("number"))
    print(f"通知件数: {len(notices)} (発出日不明: {no_date} / 番号不明: {no_number})")
    print(f"出力: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
