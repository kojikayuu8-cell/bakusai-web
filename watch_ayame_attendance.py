#!/usr/bin/env python3
"""あやめの当日出勤を監視し、お気に入りの差分だけアラートする。

使い方:
  python3 watch_ayame_attendance.py            # 取得して差分表示
  python3 watch_ayame_attendance.py --apply    # 差分時に保存・サイト更新
  python3 watch_ayame_attendance.py --notify   # お気に入り差分時に Webhook / Issue

通知対象は data/watch_favorites.json の shops.ayame（サイトのお気に入りと同期）。

環境変数:
  ATTENDANCE_WEBHOOK_URL  Discord / Slack 互換の Incoming Webhook
  GITHUB_TOKEN            GitHub Issue コメント用（Actions では自動）
  GITHUB_REPOSITORY       owner/repo（Actions では自動）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collect_shop_data import scrape_attendance
from shops_lib import load_shop_map

ROOT = Path(__file__).resolve().parent
SHOP_ID = "ayame"
DATA_DIR = ROOT / "data" / SHOP_ID
ATTENDANCE_PATH = DATA_DIR / "attendance.json"
STATE_PATH = DATA_DIR / "attendance_watch_state.json"
WATCH_FAVORITES_PATH = ROOT / "data" / "watch_favorites.json"
DOCS_WATCH_FAVORITES_PATH = ROOT / "docs" / "data" / "watch_favorites.json"
DOCS_JSON = ROOT / "docs" / "data" / f"{SHOP_ID}.json"
JST = timezone(timedelta(hours=9))
SITE_URL = "https://kojikayuu8-cell.github.io/bakusai-web/?shop=ayame#today"
FAV_SITE_URL = "https://kojikayuu8-cell.github.io/bakusai-web/?shop=ayame#fav"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def jst_now_label() -> str:
    return datetime.now(JST).strftime("%Y-%m-%d %H:%M JST")


def girl_key(g: dict) -> tuple[str, str, str]:
    name = str(g.get("name") or "").strip()
    working = str(g.get("working") or "").strip()
    status = str(g.get("status") or "").strip()
    return name, working, status


def snapshot_from_attendance(payload: dict) -> dict:
    girls = []
    for g in payload.get("girls") or []:
        name, working, status = girl_key(g)
        if not name:
            continue
        girls.append({"name": name, "working": working, "status": status})
    girls.sort(key=lambda x: x["name"])
    raw = json.dumps(girls, ensure_ascii=False, sort_keys=True)
    return {
        "shop_id": SHOP_ID,
        "date_label": payload.get("date_label") or "",
        "count": len(girls),
        "fingerprint": hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16],
        "girls": girls,
        "fetched_at": payload.get("fetched_at") or utc_now(),
    }


def load_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def diff_snapshots(old: dict | None, new: dict) -> dict:
    old_map = {
        g["name"]: g for g in ((old or {}).get("girls") or []) if g.get("name")
    }
    new_map = {g["name"]: g for g in (new.get("girls") or []) if g.get("name")}
    added = []
    removed = []
    changed = []
    for name, g in new_map.items():
        if name not in old_map:
            added.append(g)
        else:
            prev = old_map[name]
            if (prev.get("working"), prev.get("status")) != (
                g.get("working"),
                g.get("status"),
            ):
                changed.append({"name": name, "from": prev, "to": g})
    for name, g in old_map.items():
        if name not in new_map:
            removed.append(g)
    changed_flag = bool(added or removed or changed) or (
        (old or {}).get("fingerprint") != new.get("fingerprint")
    )
    return {
        "changed": changed_flag,
        "added": added,
        "removed": removed,
        "updated": changed,
        "old_count": len(old_map),
        "new_count": len(new_map),
    }


def format_girl(g: dict) -> str:
    bits = [g.get("name") or "?"]
    if g.get("working"):
        bits.append(str(g["working"]))
    if g.get("status"):
        bits.append(str(g["status"]))
    return " / ".join(bits)


def load_watch_favorites(shop_id: str = SHOP_ID) -> list[str]:
    """data/watch_favorites.json から店舗の通知対象名を読む。"""
    payload = load_json(WATCH_FAVORITES_PATH) or load_json(DOCS_WATCH_FAVORITES_PATH) or {}
    shops = payload.get("shops") if isinstance(payload.get("shops"), dict) else {}
    raw = shops.get(shop_id)
    if raw is None:
        raw = payload.get(shop_id)
    if not isinstance(raw, list):
        return []
    names: list[str] = []
    seen: set[str] = set()
    for item in raw:
        name = str(item or "").strip()
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def filter_diff_for_favorites(diff: dict, names: list[str]) -> dict:
    """全体差分からお気に入り分だけ残す。リストが空なら通知なし。"""
    watch = {n for n in names if n}
    if not watch:
        return {
            "changed": False,
            "added": [],
            "removed": [],
            "updated": [],
            "old_count": diff.get("old_count", 0),
            "new_count": diff.get("new_count", 0),
            "watch_count": 0,
            "watchlist_empty": True,
            "full_changed": bool(diff.get("changed")),
        }
    added = [g for g in (diff.get("added") or []) if g.get("name") in watch]
    removed = [g for g in (diff.get("removed") or []) if g.get("name") in watch]
    updated = [u for u in (diff.get("updated") or []) if u.get("name") in watch]
    return {
        "changed": bool(added or removed or updated),
        "added": added,
        "removed": removed,
        "updated": updated,
        "old_count": diff.get("old_count", 0),
        "new_count": diff.get("new_count", 0),
        "watch_count": len(watch),
        "watchlist_empty": False,
        "full_changed": bool(diff.get("changed")),
    }


def build_message(diff: dict, snap: dict, *, favorites_only: bool = True) -> str:
    title = "【あやめ お気に入り出勤】" if favorites_only else "【あやめ 出勤更新】"
    lines = [
        f"{title}{jst_now_label()}",
        f"全体出勤 {diff['old_count']} → {diff['new_count']} 名"
        + (f"（{snap.get('date_label')}）" if snap.get("date_label") else ""),
    ]
    if favorites_only:
        if diff.get("watchlist_empty"):
            lines.append("通知リストが空です。サイトのお気に入りページで書き出して更新してください。")
            lines.append(FAV_SITE_URL)
            return "\n".join(lines)
        lines.append(f"監視お気に入り {diff.get('watch_count', 0)} 名")
    if diff["added"]:
        lines.append("追加:")
        lines.extend(f"  + {format_girl(g)}" for g in diff["added"])
    if diff["removed"]:
        lines.append("削除:")
        lines.extend(f"  - {format_girl(g)}" for g in diff["removed"])
    if diff["updated"]:
        lines.append("変更:")
        for row in diff["updated"]:
            lines.append(
                f"  * {row['name']}: {format_girl(row['from'])} → {format_girl(row['to'])}"
            )
    if not (diff["added"] or diff["removed"] or diff["updated"]):
        if favorites_only and diff.get("full_changed"):
            lines.append("お気に入り以外の出勤変化のみ（通知スキップ対象）")
        elif diff["changed"]:
            lines.append("（並び以外のメタ情報が変化）")
        else:
            lines.append("お気に入りの出勤変化なし")
    lines.append(SITE_URL)
    return "\n".join(lines)


def post_webhook(url: str, text: str) -> None:
    # Discord: content / Slack: text の両対応
    body = json.dumps(
        {"content": text, "text": text, "username": "ayame-attendance"},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "ayame-watch/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def ensure_alert_issue(token: str, repo: str) -> int | None:
    """固定タイトルの Issue を用意し、番号を返す。"""
    title = "あやめ出勤アラート"
    api = f"https://api.github.com/repos/{repo}/issues"
    # search open issues by title via list
    req = urllib.request.Request(
        f"{api}?state=open&per_page=50",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "ayame-watch/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        issues = json.loads(resp.read().decode("utf-8"))
    for issue in issues:
        if issue.get("title") == title:
            return int(issue["number"])
    payload = json.dumps(
        {
            "title": title,
            "body": (
                "あやめの当日出勤のうち、data/watch_favorites.json のお気に入りに変化があったときコメントします。\n"
                f"サイト: {SITE_URL}\n"
                f"お気に入り: {FAV_SITE_URL}\n"
            ),
            "labels": ["attendance-alert"],
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        api,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "ayame-watch/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            created = json.loads(resp.read().decode("utf-8"))
        return int(created["number"])
    except urllib.error.HTTPError as exc:
        # label が無い場合は labels なしで再試行
        if exc.code != 422:
            raise
        payload = json.dumps(
            {
                "title": title,
                "body": (
                    "あやめの当日出勤のうち、data/watch_favorites.json のお気に入りに変化があったときコメントします。\n"
                    f"サイト: {SITE_URL}\n"
                    f"お気に入り: {FAV_SITE_URL}\n"
                ),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            api,
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "ayame-watch/1.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            created = json.loads(resp.read().decode("utf-8"))
        return int(created["number"])


def comment_on_issue(token: str, repo: str, number: int, text: str) -> None:
    api = f"https://api.github.com/repos/{repo}/issues/{number}/comments"
    payload = json.dumps({"body": f"```\n{text}\n```"}, ensure_ascii=False).encode(
        "utf-8"
    )
    req = urllib.request.Request(
        api,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "ayame-watch/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def notify(text: str) -> list[str]:
    sent: list[str] = []
    errors: list[str] = []
    webhook = (os.environ.get("ATTENDANCE_WEBHOOK_URL") or "").strip()
    if webhook:
        try:
            post_webhook(webhook, text)
            sent.append("webhook")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"webhook: {exc}")
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    repo = (os.environ.get("GITHUB_REPOSITORY") or "").strip()
    if token and repo:
        try:
            number = ensure_alert_issue(token, repo)
            if number is not None:
                comment_on_issue(token, repo, number, text)
                sent.append(f"github-issue#{number}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"github: {exc}")
    if errors:
        print("notify partial errors: " + " | ".join(errors), file=sys.stderr)
    return sent


def patch_docs_json(attendance: dict) -> bool:
    """docs/data/ayame.json の当日ステータスだけ軽く更新。"""
    docs = load_json(DOCS_JSON)
    if not docs:
        return False
    from build_from_local import apply_attendance_status

    schedule = docs.get("schedule") or []
    staff = docs.get("staff") or []
    apply_attendance_status(schedule, staff, attendance)
    docs["schedule"] = schedule
    docs["staff"] = staff
    docs["updated_at"] = jst_now_label()
    docs["source_fetched_at"] = attendance.get("fetched_at") or utc_now()
    DOCS_JSON.write_text(
        json.dumps(docs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="差分があるとき attendance / state / docs を更新する",
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        help="差分があるとき Webhook / GitHub Issue で通知する",
    )
    parser.add_argument(
        "--force-notify",
        action="store_true",
        help="差分がなくても現在の出勤を通知する（疎通確認用）",
    )
    args = parser.parse_args()

    # サイトから自動送信されたお気に入りを先に拾う（失敗しても監視は続ける）
    try:
        from pull_watch_favorites import (
            fetch_latest_from_webhook,
            load_json as load_sync_json,
            write_watch_files,
            SYNC_CONF,
        )

        sync_conf = load_sync_json(SYNC_CONF) or {}
        latest_fav = fetch_latest_from_webhook(sync_conf)
        if latest_fav:
            counts = {
                k: len(v) for k, v in (latest_fav.get("shops") or {}).items() if v
            }
            updated_at = str(latest_fav.get("updated_at") or "")
            from_site = "T" in updated_at and updated_at.endswith("Z")
            if counts or from_site:
                write_watch_files(
                    {
                        "updated_at": latest_fav.get("updated_at") or utc_now(),
                        "note": latest_fav.get("note"),
                        "shops": latest_fav.get("shops") or {},
                    }
                )
                print(f"favorites pulled counts={counts}")
            else:
                print("favorites pull: empty placeholder skipped")
        else:
            print("favorites pull: inbox empty")
    except Exception as exc:  # noqa: BLE001
        print(f"favorites pull skipped: {exc}", file=sys.stderr)

    shops = load_shop_map()
    if SHOP_ID not in shops:
        print(f"shop {SHOP_ID} not found in data/shops.json", file=sys.stderr)
        return 2
    cfg = shops[SHOP_ID]
    print(f"fetch attendance {cfg['name']} id={cfg['fujoho_id']} ...")
    attendance = scrape_attendance(cfg["fujoho_id"], cfg["id"], cfg["name"])
    new_snap = snapshot_from_attendance(attendance)
    old_state = load_json(STATE_PATH) or {}
    old_snap = old_state.get("snapshot")
    if not old_snap and ATTENDANCE_PATH.is_file():
        prev = load_json(ATTENDANCE_PATH)
        if prev:
            old_snap = snapshot_from_attendance(prev)

    diff = diff_snapshots(old_snap, new_snap)
    watch_names = load_watch_favorites(SHOP_ID)
    fav_diff = filter_diff_for_favorites(diff, watch_names)
    print(
        f"fingerprint {((old_snap or {}).get('fingerprint') or '-')} -> {new_snap['fingerprint']} "
        f"count {diff['old_count']} -> {diff['new_count']} "
        f"full_changed={diff['changed']} fav_changed={fav_diff['changed']} "
        f"watchlist={len(watch_names)}"
    )
    message = build_message(fav_diff, new_snap, favorites_only=True)
    print(message)

    if not diff["changed"] and not args.force_notify:
        # 取得時刻だけは進めるが、通知はしない
        if args.apply:
            ATTENDANCE_PATH.write_text(
                json.dumps(attendance, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return 0

    if args.apply and diff["changed"]:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ATTENDANCE_PATH.write_text(
            json.dumps(attendance, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        STATE_PATH.write_text(
            json.dumps(
                {
                    "updated_at": utc_now(),
                    "snapshot": new_snap,
                    "last_diff": {
                        "added": diff["added"],
                        "removed": diff["removed"],
                        "updated": [
                            {
                                "name": u["name"],
                                "from": u["from"],
                                "to": u["to"],
                            }
                            for u in diff["updated"]
                        ],
                    },
                    "last_fav_diff": {
                        "added": fav_diff["added"],
                        "removed": fav_diff["removed"],
                        "updated": [
                            {
                                "name": u["name"],
                                "from": u["from"],
                                "to": u["to"],
                            }
                            for u in fav_diff["updated"]
                        ],
                        "watch_count": fav_diff.get("watch_count", 0),
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        patched = patch_docs_json(attendance)
        print(f"saved attendance + state; docs_patched={patched}")

    should_notify = args.notify and (
        fav_diff["changed"]
        or (
            args.force_notify
            and (bool(watch_names) or fav_diff.get("watchlist_empty"))
        )
    )
    if args.notify and diff["changed"] and not fav_diff["changed"]:
        if fav_diff.get("watchlist_empty"):
            print("notify skipped: watch_favorites.json の ayame が空")
        else:
            print("notify skipped: お気に入り以外の出勤変化のみ")

    if should_notify:
        if args.force_notify and not fav_diff["changed"]:
            # 疎通: 監視リストにある現在出勤だけ抜粋
            watch_set = set(watch_names)
            current = [
                g for g in (new_snap.get("girls") or []) if g.get("name") in watch_set
            ]
            force_lines = [
                f"【あやめ お気に入り出勤・疎通】{jst_now_label()}",
                f"監視お気に入り {len(watch_names)} 名 / いま出勤中 {len(current)} 名",
            ]
            if fav_diff.get("watchlist_empty"):
                force_lines.append(
                    "通知リストが空です。お気に入りページで書き出して更新してください。"
                )
                force_lines.append(FAV_SITE_URL)
            else:
                if current:
                    force_lines.append("いま出勤:")
                    force_lines.extend(f"  · {format_girl(g)}" for g in current)
                else:
                    force_lines.append("監視中のお気に入りはいま出勤表にいません。")
                force_lines.append(SITE_URL)
            message = "\n".join(force_lines)
            print(message)
        channels = notify(message)
        if channels:
            print("notified via: " + ", ".join(channels))
        else:
            print(
                "no notify channel configured "
                "(set ATTENDANCE_WEBHOOK_URL and/or GITHUB_TOKEN)",
                file=sys.stderr,
            )
            if os.environ.get("CI"):
                return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
