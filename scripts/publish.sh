#!/usr/bin/env bash
# ローカル確認済みの内容を main に push する
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

MSG="${1:-Update docs site after local check}"

echo "== 1. データ反映（任意で最新化）=="
if [[ "${SKIP_SYNC:-}" != "1" ]]; then
  python3 sync_web_data.py
else
  echo "SKIP_SYNC=1 のため sync を飛ばします"
fi

echo "== 2. ローカル確認のリマインド =="
echo "先に scripts/dev.sh で http://127.0.0.1:8765/ を見てください。"
if [[ "${ASSUME_OK:-}" != "1" ]]; then
  read -r -p "ローカルで問題なければ Enter（中止は Ctrl+C）: " _
fi

echo "== 3. GitHub へ =="
git fetch origin main
git checkout main
git pull --ff-only origin main || true

git add docs data sync_web_data.py build_from_local.py README.md scripts collect.py requirements.txt .gitignore 2>/dev/null || true
# 収集テキスト・状態・作業ゴミは上げない
git reset HEAD -- result_*.txt state.json state.json.tmp .artifacts collect_hira.started mire_work 2>/dev/null || true

if git diff --cached --quiet; then
  echo "上げる変更がありません。"
  git status -sb
  exit 0
fi

git commit -m "$MSG"
git push origin main
echo "完了: https://github.com/kojikayuu8-cell/bakusai-web"
echo "Pages: https://kojikayuu8-cell.github.io/bakusai-web/ （/docs 設定後）"
