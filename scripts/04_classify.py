#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通知本文・タイトル・番号から、医療機器規制業務でよく使われる切り口で
複数カテゴリを自動付与する。

カテゴリ定義は data/categories.json に記述する（無ければ既定値で生成する）。
本スクリプトの分類はキーワード辞書ベースの単純判定であり、後から手動補正できるよう
data/notices_with_text.json の "categories" フィールドにリストとして格納する。

入力 : data/notices_with_text.json
出力 : data/notices_with_text.json （categories を上書き）
       data/categories.json         （カテゴリ定義の保存／読込）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# 各カテゴリ -> 判定キーワード（OR条件）。ヒットしたカテゴリを全て付与する。
# キーワードは本文・タイトル・番号を結合した文字列に対して部分一致で照合する。
DEFAULT_CATEGORIES: dict[str, dict] = {
    "承認・認証申請": {
        "description": "製造販売承認申請、認証申請、申請区分、添付資料に関する通知",
        "keywords": [
            "承認申請", "認証申請", "申請書", "申請区分", "申請者", "添付資料",
            "承認審査", "認証基準", "新医療機器", "改良医療機器", "後発医療機器",
            "ＳＴＥＤ", "STED",
        ],
    },
    "一部変更承認・軽微変更": {
        "description": "一部変更承認申請（一変）、軽微変更届に関する通知",
        "keywords": [
            "一部変更", "一変", "軽微変更", "軽微な変更", "変更計画", "PACMP",
        ],
    },
    "QMS適合性調査": {
        "description": "QMS適合性調査、QMS基準、QMS省令、品質マネジメントシステム",
        "keywords": [
            "QMS", "品質マネジメント", "適合性調査", "ＱＭＳ", "実地調査",
            "書面調査", "適合性書面", "省令169",
        ],
    },
    "GVP・市販後安全": {
        "description": "GVP、製造販売後安全管理、市販後の安全対策、副作用・不具合報告",
        "keywords": [
            "GVP", "製造販売後", "市販後安全", "市販後", "副作用", "不具合報告",
            "安全管理", "リスクコミュニケーション", "再審査", "再評価",
        ],
    },
    "添付文書・表示": {
        "description": "添付文書、使用上の注意、表示、UDI、バーコード、トレーサビリティ",
        "keywords": [
            "添付文書", "使用上の注意", "表示記載", "電子化された添付文書", "電子添文",
            "UDI", "バーコード", "トレーサビリティ", "符号", "GS1",
        ],
    },
    "GCP・治験": {
        "description": "治験、医療機器GCP、臨床試験、特定臨床研究",
        "keywords": [
            "治験", "ＧＣＰ", "GCP", "臨床試験", "臨床評価", "特定臨床研究",
            "臨床研究", "治験計画届",
        ],
    },
    "プログラム医療機器（SaMD）": {
        "description": "プログラム医療機器、SaMD、AI／機械学習を用いた医療機器",
        "keywords": [
            "プログラム医療機器", "SaMD", "ＳａＭＤ", "ソフトウェア", "AI",
            "機械学習", "人工知能", "アプリケーション",
        ],
    },
    "体外診断用医薬品（IVD）": {
        "description": "体外診断用医薬品、IVD、検査薬",
        "keywords": [
            "体外診断", "IVD", "ＩＶＤ", "診断薬", "コンパニオン診断",
            "次世代シーケンス", "シークエンサ",
        ],
    },
    "再製造単回使用医療機器（R-SUD）": {
        "description": "再製造単回使用医療機器、R-SUD、SUD",
        "keywords": [
            "再製造", "再製造単回使用", "Ｒ−ＳＵＤ", "R-SUD", "ＲＳＵＤ", "RSUD",
            "単回使用医療機器",
        ],
    },
    "登録認証機関・認証基準": {
        "description": "指定高度管理医療機器等の認証、登録認証機関",
        "keywords": [
            "登録認証機関", "認証機関", "指定高度管理医療機器", "認証基準",
        ],
    },
    "製造販売業・製造業許可": {
        "description": "製造販売業許可、製造業登録、業許可・更新",
        "keywords": [
            "製造販売業", "製造業の登録", "製造業許可", "業許可", "業の許可",
            "業許可更新", "登録更新",
        ],
    },
    "外国製造医療機器": {
        "description": "外国製造業者、外国特例認証、選任製造販売業者",
        "keywords": [
            "外国製造", "外国特例", "外国製造業者", "選任製造販売業者", "DMAH",
        ],
    },
    "コンビネーション製品": {
        "description": "医薬品・医療機器・再生医療等製品のコンビネーション製品",
        "keywords": [
            "コンビネーション製品", "コンビネーション", "薬剤を含有",
            "薬剤含有医療機器", "コンビ製品",
        ],
    },
    "再生医療等製品": {
        "description": "再生医療等製品の規制関連",
        "keywords": [
            "再生医療等製品", "再生医療", "ヒト細胞", "細胞加工",
        ],
    },
    "基本要件基準・JIS・国際規格": {
        "description": "基本要件基準、JIS、IEC、ISO 等の規格適合性",
        "keywords": [
            "基本要件基準", "ＪＩＳ", "JIS", "IEC", "ISO", "国際規格", "整合規格",
        ],
    },
    "生物学的安全性": {
        "description": "生物由来原料、生物学的安全性評価、滅菌、ウイルス安全性",
        "keywords": [
            "生物学的安全性", "生物由来", "滅菌", "ウイルス安全性", "エンドトキシン",
            "細胞毒性", "ＩＳＯ１０９９３", "ISO 10993",
        ],
    },
    "クラス分類・一般的名称": {
        "description": "クラス分類告示、一般的名称、JMDN",
        "keywords": [
            "一般的名称", "クラス分類", "JMDN", "ＪＭＤＮ", "高度管理医療機器",
            "管理医療機器", "一般医療機器",
        ],
    },
    "FD申請・電子申請": {
        "description": "FD申請、電子申請、e-Gov、電磁的記録、電子署名",
        "keywords": [
            "FD申請", "ＦＤ申請", "電子申請", "e-Gov", "電磁的記録", "電子署名",
            "フレキシブルディスク",
        ],
    },
    "Q&A・事務連絡": {
        "description": "Q&A 通知や事務連絡（番号「事務連絡」を含むもの）",
        "keywords": [
            "Ｑ＆Ａ", "Q&A", "Ｑ＆Ａ", "質疑応答集", "事務連絡",
        ],
    },
    "承認基準・審査ガイドライン": {
        "description": "個別品目の審査ガイドライン、承認基準、評価指標",
        "keywords": [
            "審査ガイドライン", "評価指標", "承認基準", "次世代医療機器評価指標",
            "ガイダンス",
        ],
    },
}


def normalize(s: str) -> str:
    return s.replace("　", " ")


def _hit(haystack: str, kw: str) -> int:
    return haystack.count(kw)


def classify(title: str, number: str, body: str,
             definitions: dict[str, dict],
             max_categories: int = 4) -> list[str]:
    """タイトル・番号・本文を別々に評価し、合計スコアの高いカテゴリを返す。

    スコアは
      - タイトル一致 ×5
      - 番号一致     ×3
      - 本文中の出現回数 ×1（最大10でクリップ）
    title での一致は最も強いシグナルなので必ず採用する。
    body のみでヒットしたカテゴリは合計2回以上の出現を要件とする。
    """
    title_n = normalize(title).lower()
    number_n = normalize(number).lower()
    body_n = normalize(body).lower()

    scored: list[tuple[float, str, dict[str, int]]] = []
    for cat, spec in definitions.items():
        title_hit = body_hit = number_hit = 0
        for kw in spec["keywords"]:
            kw_l = kw.lower()
            if not kw_l:
                continue
            title_hit += 1 if kw_l in title_n else 0
            number_hit += 1 if kw_l in number_n else 0
            body_hit += min(_hit(body_n, kw_l), 10)
        score = title_hit * 5 + number_hit * 3 + body_hit
        if title_hit + number_hit > 0 or body_hit >= 2:
            scored.append((score, cat, {
                "title_hit": title_hit, "number_hit": number_hit, "body_hit": body_hit,
            }))
    scored.sort(reverse=True)
    return [cat for _, cat, _ in scored[:max_categories]]


def main() -> int:
    cats_path = DATA_DIR / "categories.json"
    if cats_path.exists():
        with cats_path.open(encoding="utf-8") as f:
            definitions = json.load(f)
    else:
        definitions = DEFAULT_CATEGORIES
        with cats_path.open("w", encoding="utf-8") as f:
            json.dump(definitions, f, ensure_ascii=False, indent=2)
        print(f"カテゴリ定義を新規作成: {cats_path}")

    src = DATA_DIR / "notices_with_text.json"
    with src.open(encoding="utf-8") as f:
        notices = json.load(f)

    counts: dict[str, int] = {c: 0 for c in definitions}
    no_cat = 0
    for n in notices:
        cats = classify(
            n.get("title", ""),
            n.get("number", ""),
            n.get("body_text", ""),
            definitions,
        )
        # 番号「事務連絡」を持つ通知は無条件で「Q&A・事務連絡」を補完する
        if "事務連絡" in n.get("number", "") and "Q&A・事務連絡" not in cats:
            cats.append("Q&A・事務連絡")
        n["categories"] = cats
        if not cats:
            no_cat += 1
        for c in cats:
            counts[c] = counts.get(c, 0) + 1

    with src.open("w", encoding="utf-8") as f:
        json.dump(notices, f, ensure_ascii=False)

    print(f"分類完了: {len(notices)}件 / カテゴリ未付与: {no_cat}件")
    print("カテゴリ別件数:")
    for cat, cnt in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"  {cnt:4d}  {cat}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
