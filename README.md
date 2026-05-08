# PMDA 医療機器関連通知 検索DB

PMDA（独立行政法人 医薬品医療機器総合機構）が公開している、医療機器関連通知のページ及び関連サブページに掲載されているPDF通知を、ブラウザ上でキーワード検索・カテゴリ絞り込み・日付範囲指定・掲載元ページ絞り込みによって検索できるようにする静的サイト一式である。

メインページ: <https://www.pmda.go.jp/review-services/drug-reviews/about-reviews/devices/0039.html>

巡回対象のサブページ:
- 医療機器等条件付き承認制度（/devices/0042.html）
- 再製造単回使用医療機器（/devices/0044.html）
- 臨床試験の試験成績に関する資料の提出範囲（/devices/0045.html）
- 一部変更に伴う軽微変更手続き（/devices/0043.html）
- プログラム医療機器（/devices/0053.html）
- QMS適合性調査（/qms/0003.html）
- 非臨床試験（/inspections/devices/0004.html）
- GCP（医療機器）（/inspections/devices/0006.html）
- GPSP（医療機器）（/inspections/devices/0008.html）
- GLP施設調査（/inspections/drugs/0009.html）
- 添付文書（/safety/consultation-for-mah/0002.html）
- 外国製造業者の登録（/foreign-mfr/0010.html）
- 誤接続防止コネクタ（/medical-safety-info/0185.html）

## 主な機能

- 通知の **タイトル・番号・本文・発出日・カテゴリ・掲載元ページ** を対象としたAND検索
- カテゴリは複数付与でき、絞り込みは OR 条件と AND 条件を切替可能
- 掲載元ページ（メインページ／プログラム関係／添付文書／QMS等）でも絞り込み可能
- ヒットしたキーワードはタイトル・番号・本文・スニペットの全てでハイライト表示
- 通知行をクリックすると **画面右半分にサイドピーク**（Notion風）が開き、**PDF原本を直接プレビュー** 表示
- サイドピーク内ではタブ切替で「PDF原本」と「本文（抽出テキスト）」を行き来可能
- Esc キー又は背景クリックでサイドピークを閉じられる
- 各通知から PMDA の PDF 原本（及び English Version がある場合はそのリンク）にも直接遷移可能
- すべて静的ファイル（HTML / JSON / PDF）のみで構成され、GitHub Pages 等にそのまま公開可能

## PDFサイドピークについて

PMDA が配信するPDFは `X-Frame-Options: SAMEORIGIN` が付与されているため、外部サイトからの iframe 直接埋め込みが拒否される。これを回避するため、本リポジトリでは取得したPDFを `site/pdfs/` 配下に同梱し、GitHub Pages から **同一オリジンで再配信** する方式を採用している。重複する内容のPDFは MD5 ハッシュで検出して 1 ファイルに統合しているため、ストレージ消費を抑えている（同一内容の通知が複数の掲載元に登場するケースに対応）。

PDFを同梱しない構成にしたい場合は、`scripts/05_build_site.py` の `bundle_pdfs()` 呼び出しをスキップするよう改修するか、`data.json` の `pdf_local` を空文字に置換すれば、PMDA のリンクへの遷移のみで動作する（サイドピーク内では「PDFは同梱されていません」表示となる）。

## ディレクトリ構成

```
pmda-db/
  README.md
  requirements.txt
  .gitignore
  .github/workflows/pages.yml          GitHub Pages 用デプロイ定義
  scripts/
    build.py                            一括実行のエントリポイント
    01_scrape.py                        通知一覧のスクレイピング
    02_extract.py                       PDFのダウンロードとテキスト抽出
    03_ocr.py                           スキャンPDFのOCR（tesseract）
    04_classify.py                      キーワード辞書ベースのカテゴリ自動分類
    05_build_site.py                    site/ 配下を生成
    setup_ocr.sh                        日本語OCR用 traineddata の取得
    templates/index.html                検索UIのテンプレート
  data/
    notices.json                        スクレイピング結果（タイトル等のメタ情報）
    notices_with_text.json              本文・カテゴリを含む完全データ
    categories.json                     カテゴリ定義（手動編集可能）
    ocr_cache/                          PDF単位のOCR結果キャッシュ
    ocr_page_cache/                     ページ単位のOCR結果キャッシュ
  pdfs/                                 ダウンロード済みPDF（再生成可能）
  site/                                 GitHub Pages にデプロイする静的成果物
    index.html
    data.json
    categories.json
    source_pages.json
    build_info.json
    pdfs/                               原本PDF（同一オリジン配信用）
      <id>.pdf
      ...
```

### リポジトリのサイズについて

PDFを同梱する関係で、`site/pdfs/` だけで概ね **300〜400 MB** ほどの容量になる。GitHub の推奨上限は 1 GB / リポジトリであるため十分収まるが、初回 `git push` には数分かかる場合がある。Git LFS を使えば push を分割できるが、無料枠は帯域 1 GB/月に制限されるため、通常のレポジトリ管理を推奨する。

## 動作要件

| ツール | 用途 | 備考 |
|---|---|---|
| Python 3.10 以降 | スクリプト実行 | |
| `pdftotext`（poppler-utils） | テキストレイヤを持つPDFの本文抽出 | OS標準パッケージで導入可能 |
| `pdftoppm`（poppler-utils） | OCR用の画像変換 | |
| `tesseract` 4.0 以降 | OCRエンジン | 日本語データは `setup_ocr.sh` で取得 |
| `requests`, `beautifulsoup4`, `pdfminer.six` | Pythonライブラリ | `pip install -r requirements.txt` |

### 初回セットアップ

```bash
# Python 依存関係
pip install -r requirements.txt

# poppler / tesseract（Ubuntu系の例）
sudo apt-get install poppler-utils tesseract-ocr

# 日本語 traineddata を /tmp/tessdata に配置
bash scripts/setup_ocr.sh
```

## ビルド手順

すべての工程を実行する場合は次のコマンドを使用する。

```bash
python3 scripts/build.py
```

工程を個別に実行する場合の対応関係は以下のとおりである。

| 工程 | コマンド |
|---|---|
| 通知一覧のスクレイピング | `python3 scripts/01_scrape.py` |
| PDFダウンロード及び本文抽出 | `python3 scripts/02_extract.py` |
| スキャンPDFのOCR | `python3 scripts/03_ocr.py --workers 4 --dpi 150 --smallest-first` |
| カテゴリ自動分類 | `python3 scripts/04_classify.py` |
| 静的サイトの生成 | `python3 scripts/05_build_site.py` |

`build.py --rebuild-html` を指定した場合、既存の `data/notices_with_text.json` と `data/categories.json` だけを使って `site/` を再生成する。カテゴリ定義の調整後にHTMLだけ更新したい場合に有用である。

## カテゴリの手動補正

カテゴリの自動分類はキーワード辞書による単純判定であり、過剰一致や取りこぼしが起こり得る。次の方法で補正することができる。

1. `data/categories.json` を編集して、カテゴリ名・説明文・キーワード辞書を変更する。
2. 個別の通知に付与されたカテゴリを変更したい場合、`data/notices_with_text.json` の対象通知の `categories` フィールドを直接編集する。
3. その後、`python3 scripts/05_build_site.py` を実行して `site/` を更新する。`scripts/04_classify.py` を再実行すると自動分類で上書きされる点に注意する。

## GitHub Pages での公開

本リポジトリには `.github/workflows/pages.yml` が同梱されており、`main` ブランチに `site/` 配下の差分が push されると自動的に GitHub Pages にデプロイされる。

公開手順は次のとおりである。

1. GitHub にリポジトリを作成し、本ディレクトリをそのまま push する。
2. リポジトリの Settings → Pages から "Build and deployment" を **GitHub Actions** に設定する。
3. ワークフローの初回実行が完了した後、`https://<アカウント名>.github.io/<リポジトリ名>/` で検索画面が開く。

`pdfs/` 及び `data/ocr_cache*` はリポジトリに含めない設定としている。再生成したい場合はクローン後にビルドを実行する。

## ローカル動作確認

ローカルでHTMLを動作確認する場合は、`site/` ディレクトリを起点として簡易HTTPサーバを起動する。

```bash
cd site
python3 -m http.server 8000
# ブラウザで http://localhost:8000/ を開く
```

`file://` 直接オープンでは `fetch()` が失敗するため、必ずHTTPサーバ経由で開く必要がある。

## データソースと更新頻度

PMDA 側の通知ページが更新された場合、`python3 scripts/build.py` を再実行することで取得可能な範囲を最新化できる。OCRやPDFダウンロードはキャッシュ済みのものを再利用するため、初回以降の所要時間は短い。

## 既知の制約

- OCRは `tesseract_fast` の `jpn.traineddata` を用いるため、古いスキャンPDFや図表を含むページでは認識誤りが残ることがある。検索のしやすさを優先しているため、原本の文言を直接引用する用途では `pdf_url` から PDF を確認することが望ましい。
- 通知の番号や発出日が PMDA ページの記載自体に欠けている数件は、対応するフィールドが空欄のままとなる。
- カテゴリ自動分類はキーワードベースであり、文脈までは考慮しない。重要な業務判断には用いず、参考用に留める。

## 出典・ライセンス

通知本文の著作権は厚生労働省・PMDA等の発出元に帰属する。本リポジトリは公開情報の検索性向上を目的としたインデックスであり、本文を含む内容は公的資料の二次利用にあたるため、利用者の責任で原本を確認すること。

スクリプト及びHTML部分のライセンスはMITとする（任意で `LICENSE` を追加してください）。
