# bakusai-web

爆サイ.com のスレッドから、本文または引用にキーワードが含まれるレスを集めてテキストに保存します。公開されている掲示板の本文だけを対象にします。ログインはしません。

## Web（nippori-heaven）— 公開ページの見方

`docs/` は週間出勤と爆サイコメントを名前で突き合わせる静的サイトです。出勤表（`index.html`）、在籍一覧（`staff.html`）、キャストランキング（`rank.html`）があります。GitHub Pages が選べるフォルダは `/`（ルート）と `/docs` だけなので、公開用サイトはここに置きます。

**公開 URL（GitHub Pages）:** [https://kojikayuu8-cell.github.io/bakusai-web/](https://kojikayuu8-cell.github.io/bakusai-web/)  
在籍一覧: [https://kojikayuu8-cell.github.io/bakusai-web/staff.html](https://kojikayuu8-cell.github.io/bakusai-web/staff.html)  
ランキング: [https://kojikayuu8-cell.github.io/bakusai-web/rank.html](https://kojikayuu8-cell.github.io/bakusai-web/rank.html)

GitHub のリポジトリ画面はソースコードだけです。ブラウザで上記 URL を開くと Web UI が見られます（Pages 有効化後）。

### まだ Pages が無いとき（オーナーが 3 ステップで有効化）

1. リポジトリの **Settings** → 左メニュー **Pages** を開く  
2. **Build and deployment** → **Source** で **Deploy from a branch** を選ぶ  
3. **Branch** を `main`、フォルダを `/docs` にして **Save**

数分後に上記 github.io の URL が使えるようになります。

### いちばん速い見方（ワンクリック / ワンコマンド）

**すでに公開済みを見る（PCブラウザ・1クリック）**  
→ [https://kojikayuu8-cell.github.io/bakusai-web/](https://kojikayuu8-cell.github.io/bakusai-web/)

**自分のPCでローカル確認（clone 後）**

| 環境 | やり方 |
|---|---|
| macOS | `みて帳を開く.command` をダブルクリック |
| どれでも | `./scripts/open.sh`（店舗指定: `./scripts/open.sh ayame`） |
| Windows | `scripts\open.bat` |

サーバ起動とブラウザオープンまで自動です。止めるときはターミナルで Ctrl+C、またはそのポートの python http.server を終了。

### 開発の流れ（ローカル確認 → GitHub）

このプロジェクトは **先にローカルで見て、OKなら GitHub に上げる** 運用です。

```bash
# 1a) ライブ再取得（出勤・在籍・result_*.txt コメント）
python3 sync_web_data.py

# 1b) または data/{shop}/ から一括生成（店舗切替は data/shops.json 駆動）
python3 build_from_local.py
# → docs/data/{id}.json と docs/data/shops.json（bra は app.json も更新）

# 2) ローカルで確認（ワンコマンド）
./scripts/open.sh
# または裏で回し続けるだけなら ./scripts/dev.sh

# 3) 見た目・データがよければ GitHub の main へ
./scripts/publish.sh "メッセージ"
# 対話なし: ASSUME_OK=1 SKIP_SYNC=1 ./scripts/publish.sh "メッセージ"
```

### 店舗を増やす（マルチ店舗設計）

店舗定義の**唯一のソース**は `data/shops.json` です。UI の切替チップも収集もビルドもここを読みます。

```bash
# 1) レジストリに登録（フォルダも作成）
python3 scripts/add_shop.py \
  --id newshop \
  --name '新店舗' --short-name '新店' \
  --fujoho-id 12345 \
  --bakusai-url 'https://bakusai.com/thr_res/.../p=1/' \
  --official 'https://example.com/' \
  --placeholders 花子,太郎

# 2) 収集 → みて帳 JSON 生成
python3 collect_shop_data.py --shop newshop
python3 build_from_local.py --shop newshop

# 3) ローカル確認後に公開
./scripts/dev.sh
ASSUME_OK=1 SKIP_SYNC=1 ./scripts/publish.sh "Add shop"
```

レイヤは次のとおりです。

| 層 | 置き場 | 役割 |
|---|---|---|
| レジストリ | `data/shops.json` | 店名・URL・写真接頭辞 |
| 生データ | `data/{id}/` | week / roster / posts |
| 公開データ | `docs/data/{id}.json` | みて帳が読む |
| UI | `docs/shop.js` | `shops.json` からチップを動的生成 |

写真は公開サムネを `docs/assets/photos/` に同梱し、詳細は公式サイトへ誘導します。`result_*.txt` と `state.json` は収集作業用なので git に含めません。サイトへは `docs/data/*.json` 経由で反映します。

### ランキングの集計

一覧 HTML の Good/Bad は未ログインだと `?` 表示ですが、`POST /rating_list/` は数値を返します。`sync_web_data.py` と `collect.py` はこれを使って高評価・悪評を付与します。投票がどちらも 0 のときは、本文の粗めな日本語キーワード極性（よかった/神/また行きたい 対 最悪/ダメ/地雷 など）で `score` を付け、キャスト別にネットスコア・高評価件数・悪評件数・コメント数を集計します。

## セットアップ

Python 3 と Google Chrome が必要です。

```bash
pip install -r requirements.txt
```

一覧の `p=2` や `p=5` は、curl や requests だとどれも同じレス一覧に固定されます。このスクリプトは一覧をヘッドレス Chrome で開きます。別のページ番号なのに先頭のレス番号が同じだった場合は、そこで止めて、未取得のレス番号だけ `thr_res_show` から取ります。同じレスを黙って重複保存しません。

## 使い方

```bash
python3 collect.py --url 'https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/tid=13622254/ttgid=208/p=1/' --keyword ミレ --since 2024-01-01 --delay 3 --output result_mire.txt
```

引数を省略した場合の既定値は次のとおりです。

| オプション | 既定値 | 意味 |
|---|---|---|
| `--url` | 上記のスレ | 起点。ここから「前スレ」を古い方へ辿る |
| `--keyword` | ミレ | 本文または引用にこの文字列が含まれるレスだけ残す。他の名前にも変えられる |
| `--since` | 2024-01-01 | この日付以降のレスだけ保存する |
| `--delay` | 3 | HTTP リクエストの間隔（秒） |
| `--output` | スクリプトと同じ場所の `result_mire.txt` | 追記する結果ファイル |
| `--state` | スクリプトと同じ場所の `state.json` | どこまで走査したか |
| `--max-new` | 0（無制限） | この実行で新たに調べるレス数の上限。ページの途中では切らず、そのページを読み終えてから止まる |
| `--max-threads` | なし | 辿るスレ数の上限 |
| `--latest-only` | オフ | 前スレへ遡らない |
| `--reset` | オフ | `state.json` を捨てて取り直す |
| `--chrome` | 自動検出 | Chrome の実行ファイル |

起点のスレを開き、`前スレ` を古い方へ辿ります。`--since` より古いレスが出たスレで止まり、それより古いスレは開きません。

## 2回目以降は差分だけ

1回目は `--since` まで遡って走査します。リクエスト間隔は既定で 3 秒なので、2024-01-01 まで辿ると時間がかかります。途中で止めても `state.json` があれば続きから再開します。

2回目以降は、走査済みのレス番号を取り直さず、最新スレに付いた新しいレスだけを取得して結果ファイルの末尾へ追記します。すでに書いたレスは二重に書きません。

起点 URL が新しいスレに進んでいた場合は、その新しいスレと、間にできた未走査のスレだけを見ます。`history_done` の古いスレは開き直しません。

キーワードか `--since` を変えると、保存していない本文は再判定できません。別の `--state` を指定するか、`--reset` してから実行してください。

`state.json` と `result_*.txt` は収集データなので git に含めません。

## state.json

```json
{
  "version": 1,
  "keyword": "ミレ",
  "since": "2024-01-01",
  "chain_complete": false,
  "list_pagination_ok": true,
  "saved_keys": ["13622254:594"],
  "threads": {
    "13622254": {
      "title": "スレタイトル",
      "url": "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/tid=13622254/",
      "last_res": 603,
      "covered_from": 554,
      "ranges": [[554, 603]],
      "history_done": false,
      "stopped_for_since": false,
      "prev_tid": "13533457",
      "prev_url": "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/tid=13533457/"
    }
  }
}
```

- `chain_complete`: 「前スレ」を `--since` まで辿り終えたか
- `list_pagination_ok`: 一覧のページ番号が別々のレスを返しているか。false のあいだは未取得のレス番号だけ個別に取る
- `saved_keys`: 結果ファイルに書いた `スレID:レス番号`
- `threads.<tid>.last_res`: そのスレで走査した最大レス番号。次回、最新スレではこの番号より新しいレスだけを取る
- `covered_from` と `ranges`: 走査済みのレス番号の区間。この中は取り直さない
- `history_done`: そのスレはレス 1 まで、または `--since` より古いレスまで見終わった
- `stopped_for_since`: `--since` より古いレスに到達して打ち切った
- `prev_tid` / `prev_url`: 前スレ

## 結果ファイル

一致したレスごとに、レス番号、投稿日時、スレッドタイトル、スレッド URL、可能なら高評価/悪評、本文を書きます。引用内だけがキーワードに一致した場合は引用文も残します。

```
==================================================
レス番号: 594
投稿日時: 2026/12/04 18:25
スレッドタイトル: 日暮里 私のブラジャーどこいった？ ⑱
スレッドURL: https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/tid=13622254/
高評価: 0
悪評: 0
本文:
ミレちゃん苦戦してるね
```
