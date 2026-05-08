#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PMDA医療機器関連通知ページから通知一覧をスクレイピングする。

対象ページ:
  https://www.pmda.go.jp/review-services/drug-reviews/about-reviews/devices/0039.html

各 <li> には通知が1件含まれ、以下の情報を抽出する。
    - タイトル        ：「」で囲まれた本文
    - 発出日          ：YYYY年（元号X年）M月D日 形式
    - 番号            ：日付の後ろに続く 薬機発XXX 等の番号（複数の場合あり）
    - PDF URL（本文） ：通知本体のPDF
    - PDF URL（英語） ：「English Version」表記がある場合に格納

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

PAGE_URL = "https://www.pmda.go.jp/review-services/drug-reviews/about-reviews/devices/0039.html"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATE_RE = re.compile(
    r"(?P<year>\d{4})\s*年?\s*(?:（[^）]*）)?\s*(?P<month>\d{1,2})月(?P<day>\d{1,2})日"
)
SIZE_RE = re.compile(r"\[[\d.]+\s*(?:K|M|G)?B\]")
TITLE_RE = re.compile(r"「(?P<title>.+?)」", re.DOTALL)
LEAD_NUM_RE = re.compile(r"^[（(]\s*\d+\s*[)）]\s*")  # 先頭の (1) や （2） を除去


def parse_li_text(text: str) -> dict:
    raw = re.sub(r"\s+", " ", text).strip()
    cleaned = LEAD_NUM_RE.sub("", raw)
    cleaned = SIZE_RE.sub("", cleaned).strip()

    title = ""
    m = TITLE_RE.search(cleaned)
    if m:
        title = m.group("title").strip()
        # 切り出し位置以降を残し、メタ情報は本文を除いた残部から抽出する
        rest = cleaned[m.end():].strip()
    else:
        # 「」がない場合、最初の日付の前までをタイトルと仮置きする
        d = DATE_RE.search(cleaned)
        if d:
            title = cleaned[: d.start()].strip(" 　／/、,。.")
            rest = cleaned[d.start():]
        else:
            title = cleaned
            rest = ""

    issued_date = ""
    number = ""
    d = DATE_RE.search(rest)
    if d:
        issued_date = "{:04d}-{:02d}-{:02d}".format(
            int(d.group("year")), int(d.group("month")), int(d.group("day"))
        )
        rest_after = rest[d.end():]
        # 末尾の "／ English Version" 等を除去
        rest_after = re.split(r"[／/]\s*English", rest_after, maxsplit=1)[0]
        number = rest_after.strip(" 　／/、,。.")
    return {
        "title": title,
        "issued_date": issued_date,
        "number": number,
        "raw_text": raw,
    }


def main() -> int:
    sess = requests.Session()
    sess.headers.update({"User-Agent": "Mozilla/5.0 (PMDA-DB-Builder)"})
    r = sess.get(PAGE_URL, timeout=30)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")

    # PDF URLごとに <li> をマージしながら収集する
    notices: list[dict] = []
    by_url: dict[str, dict] = {}

    for li in soup.find_all("li"):
        pdf_links = [a for a in li.find_all("a", href=True)
                     if a["href"].lower().endswith(".pdf")]
        if not pdf_links:
            continue

        main_a = None
        en_a = None
        for a in pdf_links:
            txt = a.get_text(strip=True)
            if "English" in txt:
                en_a = a
            elif main_a is None:
                main_a = a
        if main_a is None:
            main_a = pdf_links[0]

        full_url = urljoin(PAGE_URL, main_a["href"])
        li_text = li.get_text(" ", strip=True)

        if full_url in by_url:
            # 既存の通知に同じPDF URLを参照する <li> がある場合、テキストを連結する
            existing = by_url[full_url]
            existing["_raw_combined"] += " " + li_text
            if en_a is not None and "english_pdf_url" not in existing:
                existing["english_pdf_url"] = urljoin(PAGE_URL, en_a["href"])
            continue

        meta: dict = {"_raw_combined": li_text}
        meta["pdf_url"] = full_url
        meta["pdf_filename"] = os.path.basename(main_a["href"])
        if en_a is not None:
            meta["english_pdf_url"] = urljoin(PAGE_URL, en_a["href"])
        by_url[full_url] = meta
        notices.append(meta)

    # 連結後のテキストを再パースして title / issued_date / number を付与する
    for meta in notices:
        parsed = parse_li_text(meta["_raw_combined"])
        meta["title"] = parsed["title"]
        meta["issued_date"] = parsed["issued_date"]
        meta["number"] = parsed["number"]
        meta["raw_text"] = parsed["raw_text"]
        del meta["_raw_combined"]

    def sort_key(n: dict):
        d = n.get("issued_date", "")
        return (d if d else "9999-99-99", n.get("pdf_filename", ""))

    notices.sort(key=sort_key)
    for i, n in enumerate(notices, start=1):
        n["id"] = f"N{i:04d}"

    out_path = DATA_DIR / "notices.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(notices, f, ensure_ascii=False, indent=2)

    no_date = sum(1 for n in notices if not n["issued_date"])
    no_number = sum(1 for n in notices if not n["number"])
    print(f"通知件数: {len(notices)}  (発出日不明: {no_date} / 番号不明: {no_number})")
    print(f"出力: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
