#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本文抽出ができなかった（pdftotextで0文字に近い）スキャンPDFに対し、
tesseract で日本語OCRをかけて本文テキストを補完する。

事前に jpn.traineddata を /tmp/tessdata に配置済みであることを前提とする。

入出力:
  入力 : data/notices_with_text.json
  出力 : data/notices_with_text.json     OCR結果を反映して上書き
  キャッシュ: data/ocr_cache/<id>.txt   各PDFのOCR結果（再実行時はキャッシュを再利用）
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PDF_DIR = ROOT / "pdfs"
CACHE_DIR = DATA_DIR / "ocr_cache"
PAGE_CACHE_DIR = DATA_DIR / "ocr_page_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
PAGE_CACHE_DIR.mkdir(parents=True, exist_ok=True)

TESSDATA = os.environ.get("TESSDATA_PREFIX", "/tmp/tessdata")
TESSERACT = shutil.which("tesseract")
PDFTOPPM = shutil.which("pdftoppm")


def _pdf_page_count(pdf_path: Path) -> int:
    r = subprocess.run([shutil.which("pdfinfo"), str(pdf_path)],
                       capture_output=True, timeout=30)
    for line in r.stdout.decode("utf-8", "ignore").splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":")[1].strip())
    return 0


def _ocr_single_page(pdf_path: Path, page_no: int, dpi: int, lang: str,
                     cache_path: Path | None) -> str:
    if cache_path is not None and cache_path.exists():
        return cache_path.read_text(encoding="utf-8")
    env = os.environ.copy()
    env["TESSDATA_PREFIX"] = TESSDATA
    with tempfile.TemporaryDirectory() as tmpd:
        prefix = os.path.join(tmpd, "p")
        subprocess.run(
            [PDFTOPPM, "-r", str(dpi), "-f", str(page_no), "-l", str(page_no),
             str(pdf_path), prefix, "-png"],
            check=True, capture_output=True, timeout=120,
        )
        pages = sorted(Path(tmpd).glob("p-*.png"))
        if not pages:
            return ""
        r = subprocess.run(
            [TESSERACT, str(pages[0]), "-", "-l", lang, "--psm", "6"],
            capture_output=True, timeout=120, env=env,
        )
        txt = r.stdout.decode("utf-8", "ignore")
    if cache_path is not None:
        cache_path.write_text(txt, encoding="utf-8")
    return txt


def ocr_pdf(pdf_path: Path, dpi: int = 200, lang: str = "jpn",
            page_cache_dir: Path | None = None,
            page_workers: int = 1) -> str:
    """1つのPDFをページ単位でOCRして本文テキストを返す。

    page_cache_dir が指定された場合、各ページの結果を <id>_p<N>.txt として
    キャッシュする。次回起動時はそのページをスキップして再開できる。

    page_workers > 1 の場合、PDF内の各ページを並列にOCRする。
    """
    pdf_id = pdf_path.stem
    if page_cache_dir is not None:
        page_cache_dir.mkdir(parents=True, exist_ok=True)
    n_pages = _pdf_page_count(pdf_path)
    if n_pages == 0:
        return ""

    cache_paths = [
        (page_cache_dir / f"{pdf_id}_p{p:03d}.txt") if page_cache_dir is not None else None
        for p in range(1, n_pages + 1)
    ]
    chunks: list[str] = [""] * n_pages
    if page_workers <= 1:
        for i, p in enumerate(range(1, n_pages + 1)):
            chunks[i] = _ocr_single_page(pdf_path, p, dpi, lang, cache_paths[i])
    else:
        with cf.ThreadPoolExecutor(max_workers=page_workers) as ex:
            futs = {
                ex.submit(_ocr_single_page, pdf_path, p, dpi, lang, cache_paths[i]): i
                for i, p in enumerate(range(1, n_pages + 1))
            }
            for fut in cf.as_completed(futs):
                idx = futs[fut]
                chunks[idx] = fut.result()
    return "\n".join(chunks)


def process(notice: dict, dpi: int, page_workers: int = 1) -> tuple[str, str, str]:
    nid = notice["id"]
    cache = CACHE_DIR / f"{nid}.txt"
    if cache.exists():
        return nid, cache.read_text(encoding="utf-8"), "cached"
    pdf = PDF_DIR / f"{nid}.pdf"
    if not pdf.exists():
        return nid, "", "missing"
    try:
        text = ocr_pdf(pdf, dpi=dpi, page_cache_dir=PAGE_CACHE_DIR,
                       page_workers=page_workers)
        cache.write_text(text, encoding="utf-8")
        return nid, text, "ocr"
    except Exception as e:  # noqa: BLE001
        return nid, "", f"error: {e}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--threshold", type=int, default=100,
                        help="この文字数未満をOCR対象とする")
    parser.add_argument("--limit", type=int, default=0, help="先頭N件のみOCR（0で全件）")
    parser.add_argument("--ids", type=str, default="",
                        help="特定の通知IDのみOCR（カンマ区切り）")
    parser.add_argument("--time-budget", type=float, default=0.0,
                        help="秒単位の処理時間予算。経過時間がこれを超えたら新規投入を止める")
    parser.add_argument("--smallest-first", action="store_true",
                        help="PDFファイルサイズの小さい順に処理する（時間予算の活用に有効）")
    parser.add_argument("--page-workers", type=int, default=1,
                        help="同一PDF内のページを並列OCRする数")
    args = parser.parse_args()

    if not TESSERACT:
        print("ERROR: tesseract が見つかりません", file=sys.stderr)
        return 2
    if not Path(TESSDATA, "jpn.traineddata").exists():
        print(f"ERROR: jpn.traineddata が {TESSDATA} に存在しません", file=sys.stderr)
        return 2

    src = DATA_DIR / "notices_with_text.json"
    with src.open(encoding="utf-8") as f:
        notices = json.load(f)
    by_id = {n["id"]: n for n in notices}

    if args.ids:
        targets = [by_id[i] for i in args.ids.split(",") if i in by_id]
    else:
        targets = [n for n in notices if n["body_chars"] < args.threshold]
    # 既にキャッシュ済みは飛ばす
    targets = [n for n in targets if not (CACHE_DIR / f"{n['id']}.txt").exists()]
    if args.smallest_first:
        targets.sort(key=lambda n: (PDF_DIR / f"{n['id']}.pdf").stat().st_size
                     if (PDF_DIR / f"{n['id']}.pdf").exists() else 0)
    if args.limit:
        targets = targets[: args.limit]

    if not targets:
        print("OCR対象なし")
        return 0
    print(f"OCR対象: {len(targets)}件 / DPI={args.dpi} / workers={args.workers}")

    t0 = time.time()
    done = 0
    submitted: list = []
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for n in targets:
            if args.time_budget and (time.time() - t0) >= args.time_budget:
                print(f"時間予算 {args.time_budget}s に到達。新規投入を停止。")
                break
            submitted.append(ex.submit(process, n, args.dpi, args.page_workers))
        for fut in cf.as_completed(submitted):
            nid, text, status = fut.result()
            done += 1
            target = by_id[nid]
            target["body_text"] = text.strip()
            target["body_chars"] = len(target["body_text"])
            target["extract_engine"] = "tesseract-jpn" if status != "cached" else "tesseract-jpn (cached)"
            if status.startswith("error"):
                target["extract_error"] = status
            print(f"[{done}/{len(submitted)}] {nid} chars={target['body_chars']} status={status}")

    with src.open("w", encoding="utf-8") as f:
        json.dump(notices, f, ensure_ascii=False)
    print(f"完了 / 経過: {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
