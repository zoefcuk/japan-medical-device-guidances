#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data/notices.json に列挙された PDF をダウンロードし、本文テキストを抽出する。

抽出戦略:
  1) poppler 由来の pdftotext コマンドが使える場合はそれを優先する（最速・安定）。
  2) 取得できない場合は pdfminer.six にフォールバックする。

出力:
  pdfs/<id>.pdf                ダウンロード済み PDF
  data/notices_with_text.json  本文テキストを含む通知一覧
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PDF_DIR = ROOT / "pdfs"
PDF_DIR.mkdir(parents=True, exist_ok=True)

PDFTOTEXT = shutil.which("pdftotext")


def normalize_text(text: str) -> str:
    text = text.replace("　", " ")
    # 文字単位で改行が入りやすいPMDAのPDFを想定し、行末空白を除去
    lines = [line.rstrip() for line in text.splitlines()]
    cleaned: list[str] = []
    for line in lines:
        cleaned.append(line)
    out = "\n".join(cleaned)
    # 連続する空行を圧縮
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def extract_pdftotext(path: Path) -> str:
    res = subprocess.run(
        [PDFTOTEXT, "-layout", "-enc", "UTF-8", str(path), "-"],
        capture_output=True, timeout=120,
    )
    if res.returncode != 0:
        raise RuntimeError(f"pdftotext failed: {res.stderr.decode('utf-8', 'ignore')[:200]}")
    return res.stdout.decode("utf-8", "ignore")


def extract_pdfminer(path: Path) -> str:
    from pdfminer.high_level import extract_text
    return extract_text(str(path)) or ""


def download(url: str, dest: Path, sess: requests.Session, retries: int = 3) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    last = None
    for i in range(retries):
        try:
            r = sess.get(url, timeout=60, stream=True)
            r.raise_for_status()
            tmp = dest.with_suffix(dest.suffix + ".part")
            with tmp.open("wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
            tmp.replace(dest)
            return
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.0 + i)
    raise RuntimeError(f"download failed: {url}: {last}")


def process_one(notice: dict, sess: requests.Session) -> dict:
    nid = notice["id"]
    dest = PDF_DIR / f"{nid}.pdf"
    out = dict(notice)
    try:
        download(notice["pdf_url"], dest, sess)
        try:
            text = extract_pdftotext(dest) if PDFTOTEXT else extract_pdfminer(dest)
            engine = "pdftotext" if PDFTOTEXT else "pdfminer"
        except Exception as e:  # noqa: BLE001
            text = extract_pdfminer(dest)
            engine = f"pdfminer (fallback: {e})"
        out["body_text"] = normalize_text(text)
        out["body_chars"] = len(out["body_text"])
        out["extract_engine"] = engine
        out["extract_error"] = ""
    except Exception as e:  # noqa: BLE001
        out["body_text"] = ""
        out["body_chars"] = 0
        out["extract_engine"] = ""
        out["extract_error"] = str(e)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=8, help="並列ダウンロード数")
    parser.add_argument("--limit", type=int, default=0, help="先頭N件のみ処理（0で全件）")
    args = parser.parse_args()

    src = DATA_DIR / "notices.json"
    with src.open(encoding="utf-8") as f:
        notices = json.load(f)
    if args.limit:
        notices = notices[: args.limit]

    sess = requests.Session()
    sess.headers.update({"User-Agent": "Mozilla/5.0 (PMDA-DB-Builder)"})

    processed: list[dict] = []
    errs = 0
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(process_one, n, sess): n for n in notices}
        for i, fut in enumerate(cf.as_completed(futs), start=1):
            res = fut.result()
            processed.append(res)
            if res["extract_error"]:
                errs += 1
                print(f"[{i}/{len(notices)}] ERROR {res['id']}: {res['extract_error'][:120]}",
                      file=sys.stderr)
            elif i % 25 == 0 or i == len(notices):
                print(f"[{i}/{len(notices)}] {res['id']} chars={res['body_chars']} engine={res['extract_engine']}")

    processed.sort(key=lambda n: n["id"])
    out_path = DATA_DIR / "notices_with_text.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(processed, f, ensure_ascii=False)
    elapsed = time.time() - t0
    print(f"完了: {len(processed)}件 / エラー: {errs} / 経過: {elapsed:.1f}s")
    print(f"出力: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
