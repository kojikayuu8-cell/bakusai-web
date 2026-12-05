# bakusai-web — キーワード差分コレクタ

爆サイ掲示板からキーワード一致レスを収集します（差分モード）。

## セットアップ

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 使い方

```bash
python collect.py
# または
python collect.py --url 'https://bakusai.com/thr_res/...' --keyword ミレ --since 2024-01-01 --delay 3 --output result_mire.txt
```

| オプション | 既定値 | 説明 |
|---|---|---|
| `--url` | 開始スレURL | リストページの入口 |
| `--keyword` | ミレ | 検索キーワード |
| `--since` | 2024-01-01 | この日付以降のレスを対象 |
| `--delay` | 3 | リクエスト間隔（秒） |
| `--output` | result_mire.txt | 結果ファイル |
| `--state` | state.json | 差分状態ファイル |
| `--max-threads` | なし | スモーク用に辿るスレ数上限 |

## 差分モード

`state.json` にスレごとの `last_scanned_rrid` / `done_to_since` を保存します。
再実行時は既知スレの新規レスのみスキャンし、未完了の古いスレだけ前スレを辿ります。
