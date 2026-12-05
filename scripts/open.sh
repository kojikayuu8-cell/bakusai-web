#!/usr/bin/env bash
# ワンコマンドでローカル nippori-heaven を開く（サーバ起動 + ブラウザ）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8765}"
SHOP="${1:-}"
BASE="http://127.0.0.1:${PORT}"
URL="$BASE/"
if [[ -n "$SHOP" ]]; then
  URL="${BASE}/?shop=${SHOP}"
fi

cd "$ROOT"
if [[ ! -f docs/index.html ]]; then
  echo "docs/index.html がありません。" >&2
  exit 1
fi

if ! curl -fsS "$BASE/" >/dev/null 2>&1; then
  # 既存の占有を解放してから起動
  if command -v lsof >/dev/null 2>&1; then
    pids="$(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)"
    if [[ -n "${pids}" ]]; then
      kill $pids 2>/dev/null || true
      sleep 0.3
    fi
  fi
  (
    cd "$ROOT/docs"
    exec python3 -m http.server "$PORT" --bind 127.0.0.1
  ) >/tmp/mitecho-open-server.log 2>&1 &
  echo $! >/tmp/mitecho-open-server.pid
  for _ in $(seq 1 40); do
    curl -fsS "$BASE/" >/dev/null 2>&1 && break
    sleep 0.15
  done
fi

if ! curl -fsS "$BASE/" >/dev/null 2>&1; then
  echo "サーバ起動に失敗しました。 /tmp/mitecho-open-server.log を見てください。" >&2
  exit 1
fi

echo "nippori-heaven: $URL"
opened=0
if command -v open >/dev/null 2>&1; then
  open "$URL" && opened=1
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$URL" >/dev/null 2>&1 && opened=1 || true
elif command -v wslview >/dev/null 2>&1; then
  wslview "$URL" && opened=1 || true
elif [[ -n "${BROWSER:-}" ]]; then
  "$BROWSER" "$URL" && opened=1 || true
fi

if [[ "$opened" -eq 0 ]]; then
  echo "ブラウザを自動起動できませんでした。次を開いてください:"
  echo "  $URL"
fi
