#!/usr/bin/env bash
# エージェントVM上のローカル確認（publish 前の最低限チェック）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8765}"
BASE="http://127.0.0.1:${PORT}"

cd "$ROOT"
if ! curl -fsS "$BASE/" >/dev/null 2>&1; then
  echo "dev server が無いので起動します: $BASE"
  ./scripts/dev.sh >/tmp/mitecho-dev.log 2>&1 &
  for _ in $(seq 1 30); do
    curl -fsS "$BASE/" >/dev/null 2>&1 && break
    sleep 0.2
  done
fi

fail=0
check() {
  local url="$1" needle="$2" label="$3"
  local body
  body="$(curl -fsS "$url")"
  if grep -Fq "$needle" <<<"$body"; then
    echo "OK  $label"
  else
    echo "NG  $label ($url に $needle が無い)"
    fail=1
  fi
}

check "$BASE/data/shops.json" '"ayame"' "shops.json にあやめ"
check "$BASE/shop.js" 'searchParams.forEach' "shop.js が name を保持"
check "$BASE/data/ayame.json" '"shop_id": "ayame"' "ayame.json"
# ランキング→出勤のクエリが落ちないことの静的確認（JS内の pageUrl 引数）
if curl -fsS "$BASE/shop.js" | grep -Fq 'params[key] = value'; then
  echo "OK  withShop が name 等のクエリを残す"
else
  echo "NG  withShop のクエリ保持が無い"
  fail=1
fi

if [[ "$fail" -ne 0 ]]; then
  echo "smoke_local FAILED"
  exit 1
fi
echo "smoke_local PASSED — ブラウザ確認はエージェント側スクショ、または自PCで ./scripts/dev.sh"
