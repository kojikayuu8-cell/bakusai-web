#!/usr/bin/env bash
# ローカル確認用サーバーを docs/ から起動する
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8765}"

cd "$ROOT"
if [[ ! -f docs/index.html ]]; then
  echo "docs/index.html がありません。先にサイトを用意してください。" >&2
  exit 1
fi

# 古いサーバーが残っていると 404 になるので、同じポートを解放する
if command -v lsof >/dev/null 2>&1; then
  pids="$(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
  if [[ -n "${pids}" ]]; then
    echo "port $PORT を使っているプロセスを止めます: $pids"
    kill $pids 2>/dev/null || true
    sleep 0.5
  fi
else
  pkill -f "http.server ${PORT}" 2>/dev/null || true
  sleep 0.5
fi

echo "ローカル確認: http://127.0.0.1:${PORT}/"
echo "  対照表     http://127.0.0.1:${PORT}/"
echo "  在籍一覧   http://127.0.0.1:${PORT}/staff.html"
echo "  ランキング http://127.0.0.1:${PORT}/rank.html"
echo "Ctrl+C で停止。問題なければ scripts/publish.sh で GitHub へ上げます。"
cd "$ROOT/docs"
exec python3 -m http.server "$PORT" --bind 127.0.0.1
