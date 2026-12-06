#!/usr/bin/env python3
"""サイトから自動送信されたお気に入りを拾って watch_favorites.json に反映する。"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote

ROOT = Path(__file__).resolve().parent
SYNC_CONF = ROOT / "data" / "favorites_sync.json"
WATCH_PATHS = [
    ROOT / "data" / "watch_favorites.json",
    ROOT / "docs" / "data" / "watch_favorites.json",
]
SHOP_IDS = ("ayame", "bra", "kazarimado", "oshinoko", "gokujo")
TEST_NOTES = {
    "cors-test",
    "plain-test",
    "form-test",
    "ntfy-test",
    "second",
    "waiting for site auto-sync",
}
TEST_NAMES = {
    ("通信テスト",),
    ("テスト花子",),
    ("フォーム",),
    ("プレーン送信",),
    ("ntfyテスト",),
    ("二通目",),
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def normalize_payload(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    shops_in = raw.get("shops") if isinstance(raw.get("shops"), dict) else raw
    if not isinstance(shops_in, dict):
        return None
    shops: dict[str, list[str]] = {}
    for shop_id in SHOP_IDS:
        names: list[str] = []
        seen: set[str] = set()
        for item in shops_in.get(shop_id) or []:
            name = str(item or "").strip()
            if name and name not in seen:
                seen.add(name)
                names.append(name)
        shops[shop_id] = names
    for key, val in shops_in.items():
        if key in shops or not isinstance(val, list):
            continue
        names = []
        seen = set()
        for item in val:
            name = str(item or "").strip()
            if name and name not in seen:
                seen.add(name)
                names.append(name)
        shops[key] = names
    raw_updated = str(raw.get("updated_at") or "").strip()
    return {
        "updated_at": raw_updated,
        "note": str(
            raw.get("note")
            or "Slack / Issue 通知は、ここに載った名前の出勤変化だけ送ります。"
        ),
        "shops": shops,
        "source": "favorites-auto-sync",
        "from_site": raw_updated.endswith("Z") and "T" in raw_updated,
    }


def is_test_payload(parsed: dict) -> bool:
    note = str(parsed.get("note") or "")
    names: list[str] = []
    shops = parsed.get("shops") if isinstance(parsed.get("shops"), dict) else {}
    for v in shops.values():
        if isinstance(v, list):
            names.extend([str(x) for x in v if x])
    if note in TEST_NOTES:
        return True
    if tuple(names) in TEST_NAMES:
        return True
    return False


def accept_payload(parsed: dict, request_id: str | None = None) -> dict | None:
    if not isinstance(parsed, dict):
        return None
    if "shops" not in parsed and not any(k in parsed for k in SHOP_IDS):
        return None
    if is_test_payload(parsed):
        return None
    normalized = normalize_payload(parsed)
    if normalized is None:
        return None
    normalized["pulled_request_id"] = request_id
    normalized["pulled_at"] = utc_now()
    return normalized


def fetch_latest_from_ntfy(conf: dict) -> dict | None:
    poll = str(conf.get("poll_url") or "").strip()
    topic = str(conf.get("topic") or "").strip()
    if not poll and topic:
        poll = f"https://ntfy.sh/{topic}/json?poll=1"
    if not poll:
        return None
    req = urllib.request.Request(
        poll,
        headers={"Accept": "application/x-ndjson, application/json", "User-Agent": "bakusai-fav-pull/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8").strip()
    if not raw:
        return None
    rows = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    # newest last in poll; walk reverse
    for row in reversed(rows):
        if row.get("event") not in (None, "message"):
            continue
        message = row.get("message")
        if not isinstance(message, str) or not message.strip():
            continue
        try:
            parsed = json.loads(message)
        except Exception:
            continue
        hit = accept_payload(parsed, request_id=str(row.get("id") or ""))
        if hit:
            return hit
    return None


def fetch_latest_from_webhook(conf: dict) -> dict | None:
    token = str(conf.get("token") or "").strip()
    if not token:
        return None
    url = f"https://webhook.site/token/{token}/requests?sorting=newest&per_page=30"
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "bakusai-fav-pull/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    for row in data.get("data") or []:
        parsed = None
        request_obj = row.get("request")
        if isinstance(request_obj, dict) and isinstance(request_obj.get("payload"), str):
            try:
                parsed = json.loads(request_obj["payload"])
            except Exception:
                parsed = None
        content = row.get("content")
        if parsed is None and content:
            try:
                parsed = json.loads(content)
            except Exception:
                if isinstance(content, str) and content.startswith("payload="):
                    try:
                        vals = parse_qs(content).get("payload") or []
                        if vals:
                            parsed = json.loads(vals[0])
                    except Exception:
                        parsed = None
        if parsed is None:
            query = row.get("query") or {}
            raw_q = query.get("payload")
            if isinstance(raw_q, list):
                raw_q = raw_q[0] if raw_q else None
            if isinstance(raw_q, str) and raw_q.strip():
                try:
                    parsed = json.loads(unquote(raw_q))
                except Exception:
                    parsed = None
        hit = accept_payload(parsed, request_id=str(row.get("uuid") or ""))
        if hit:
            return hit
    return None


def fetch_latest(conf: dict) -> dict | None:
    provider = str(conf.get("provider") or "").strip()
    if provider == "ntfy.sh" or conf.get("topic") or conf.get("poll_url"):
        try:
            hit = fetch_latest_from_ntfy(conf)
            if hit:
                return hit
        except Exception as exc:  # noqa: BLE001
            print(f"ntfy pull skipped: {exc}", file=sys.stderr)
    if conf.get("token"):
        try:
            return fetch_latest_from_webhook(conf)
        except Exception as exc:  # noqa: BLE001
            print(f"webhook pull skipped: {exc}", file=sys.stderr)
    return None


def write_watch_files(payload: dict) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    for path in WATCH_PATHS:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="取得結果を表示するだけで書かない",
    )
    args = parser.parse_args()

    conf = load_json(SYNC_CONF) or {}
    try:
        latest = fetch_latest(conf)
    except urllib.error.HTTPError as exc:
        print(f"pull failed: HTTP {exc.code}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"pull failed: {exc}", file=sys.stderr)
        return 2

    if not latest:
        print("no favorites payload in sync inbox yet")
        return 0

    counts = {k: len(v) for k, v in (latest.get("shops") or {}).items() if v}
    print(
        "pulled favorites "
        + json.dumps(
            {
                "updated_at": latest.get("updated_at"),
                "counts": counts,
                "request": latest.get("pulled_request_id"),
            },
            ensure_ascii=False,
        )
    )
    from_site = bool(latest.get("from_site"))
    if not counts and not from_site:
        print("skip write: empty placeholder in inbox")
        return 0
    if args.dry_run:
        print(json.dumps(latest, ensure_ascii=False, indent=2))
        return 0

    out = {
        "updated_at": latest.get("updated_at") or utc_now(),
        "note": latest.get("note"),
        "shops": latest.get("shops") or {},
    }
    current = load_json(WATCH_PATHS[0]) or {}
    if current.get("shops") == out.get("shops") and current.get("updated_at") == out.get(
        "updated_at"
    ):
        print("watch_favorites already up to date")
        return 0
    write_watch_files(out)
    print("wrote data/watch_favorites.json and docs/data/watch_favorites.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
