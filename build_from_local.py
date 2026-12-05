#!/usr/bin/env python3
"""data/{shop}/ の week・roster・posts から docs/data/{shop}.json を生成する。

昨日エージェントのハンドオフ（ローカル収集結果）をみて帳 UI 用に変換する。
写真は docs/assets/photos/ に同梱し、パスを相対化する。
コメントは posts.json を在籍キーワードで突き合わせ（girl あたり上限なし）。
スコアは本文ヒューリスティックのみ（大量レスへの rating_list は飛ばす）。
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sync_web_data import (
    ALIASES as BASE_ALIASES,
    build_ranking,
    heuristic_polarity,
    localize_photos,
)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DOCS_DATA = ROOT / "docs" / "data"
JST = timezone(timedelta(hours=9))

SHOP_META = {
    "bra": {
        "name": "私のブラジャーどこいった？",
        "area": "日暮里",
        "official": "https://www.mybra-dh.com/top.html",
        "staff": "https://www.mybra-dh.com/staff.html",
        "weekly": "https://fujoho.jp/index.php?p=shop_info_weekly&id=62918&h=ON",
        "bakusai": (
            "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/"
            "tid=13622254/ttgid=208/p=1/"
        ),
        "photo_prefix": "",
        "staff_photo_prefix": "s",
    },
    "kazarimado": {
        "name": "飾窓",
        "area": "日暮里",
        "official": "https://fujoho.jp/index.php?p=shop_info&id=61970",
        "staff": "https://fujoho.jp/index.php?p=shop_info&id=61970",
        "weekly": "https://fujoho.jp/index.php?p=shop_info_weekly&id=61970&h=ON",
        "bakusai": "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=5919/tid=13643066/p=1/",
        "photo_prefix": "k",
        "staff_photo_prefix": "ks",
    },
    "ayame": {
        "name": "菖蒲（あやめ）",
        "area": "日暮里",
        "official": "http://ayame.click/",
        "staff": "https://fujoho.jp/index.php?p=shop_girl_list&id=69566",
        "weekly": "https://fujoho.jp/index.php?p=shop_info_weekly&id=69566&h=ON",
        "bakusai": "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=5869/tid=13579128/p=1/",
        "photo_prefix": "a",
        "staff_photo_prefix": "as",
    },
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_time(raw: object) -> str:
    if raw is None or raw is False:
        return "—"
    if raw is True:
        return "出勤"
    text = str(raw).strip()
    if not text or text.lower() in {"none", "null", "false"}:
        return "—"
    text = text.replace("～", "~").replace("〜", "~")
    text = re.sub(r"~+", "~", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text or "—"


def schedule_from_week(week: dict) -> list[dict]:
    girls: list[dict] = []
    for g in week.get("girls") or []:
        days = []
        for d in g.get("schedule") or []:
            days.append(
                {
                    "date": d.get("date_label") or "",
                    "time": normalize_time(d.get("working")),
                }
            )
        girls.append(
            {
                "name": g.get("name") or "",
                "age": str(g.get("age") or ""),
                "photo": g.get("photo_url") or "",
                "week": days,
            }
        )
    return girls


def staff_from_roster(roster: dict) -> list[dict]:
    staff: list[dict] = []
    for g in roster.get("girls") or []:
        staff.append(
            {
                "name": g.get("name") or "",
                "age": str(g.get("age") or ""),
                "size": g.get("size") or "",
                "photo": g.get("photo_url") or "",
                "schedule_today": normalize_time(g.get("today") or g.get("working")),
                "official_href": g.get("girl_url") or "",
            }
        )
    return staff


def build_aliases(roster: dict) -> dict[str, list[str]]:
    aliases: dict[str, list[str]] = {k: list(v) for k, v in BASE_ALIASES.items()}
    for g in roster.get("girls") or []:
        name = (g.get("name") or "").strip()
        if not name:
            continue
        kws = [name]
        for kw in g.get("keywords") or []:
            if kw and kw not in kws:
                kws.append(kw)
        # keep longer / known aliases when merging
        prev = aliases.get(name) or []
        merged: list[str] = []
        for item in prev + kws:
            if item and item not in merged:
                merged.append(item)
        aliases[name] = merged
    return aliases


def res_url(post: dict) -> str:
    tid = post.get("tid") or ""
    num = post.get("num")
    acode = post.get("acode") or "3"
    ctgid = post.get("ctgid") or "103"
    bid = post.get("bid") or ""
    if not tid or num is None or not bid:
        return ""
    return (
        f"https://bakusai.com/thr_res_show/acode={acode}/ctgid={ctgid}/"
        f"bid={bid}/tid={tid}/rrid={num}/#res{num}"
    )


def match_comments(posts: list[dict], aliases: dict[str, list[str]]) -> list[dict]:
    """posts を aliases で突き合わせ。1レスに複数キャストが付くこともある。"""
    # (canon, keyword) pairs sorted by keyword length desc to prefer specific hits
    pairs: list[tuple[str, str]] = []
    for canon, kws in aliases.items():
        for kw in kws:
            if kw:
                pairs.append((canon, kw))
    pairs.sort(key=lambda x: len(x[1]), reverse=True)

    out: list[dict] = []
    for post in posts:
        body = post.get("body") or ""
        quote = post.get("quote") or ""
        blob = f"{body}\n{quote}"
        if not blob.strip():
            continue
        hit_names: list[str] = []
        seen: set[str] = set()
        for canon, kw in pairs:
            if canon in seen:
                continue
            if kw in blob:
                hit_names.append(canon)
                seen.add(canon)
        if not hit_names:
            continue
        heur = heuristic_polarity(body)
        pol = int(heur["polarity"])
        out.append(
            {
                "res": post.get("num"),
                "datetime": post.get("time") or "",
                "thread_title": post.get("title") or "",
                "thread_url": res_url(post),
                "tid": str(post.get("tid") or ""),
                "body": body,
                "quote": quote,
                "names": hit_names,
                "good": None,
                "bad": None,
                "heuristic": heur,
                "score": pol,
                "score_method": "heuristic",
                "pos": 1 if pol > 0 else 0,
                "neg": 1 if pol < 0 else 0,
                "source_file": "posts.json",
            }
        )
    return out


def build_shop(shop_id: str) -> dict:
    meta = SHOP_META[shop_id]
    shop_dir = DATA / shop_id
    week = load_json(shop_dir / "week.json")
    roster = load_json(shop_dir / "roster.json")
    posts_payload = load_json(shop_dir / "posts.json")
    posts = posts_payload.get("posts") or []

    schedule = localize_photos(
        schedule_from_week(week),
        prefix=meta["photo_prefix"],
        referer=meta["weekly"],
    )
    staff = localize_photos(
        staff_from_roster(roster),
        prefix=meta["staff_photo_prefix"],
        referer=meta.get("staff") or meta["weekly"],
    )
    # Prefer weekly local photos on staff rows when roster download failed
    by_name = {g["name"]: g for g in schedule}
    for row in staff:
        weekly = by_name.get(row["name"])
        if weekly and weekly.get("photo") and (
            not row.get("photo") or str(row["photo"]).startswith("http")
        ):
            row["photo"] = weekly["photo"]

    aliases = build_aliases(roster)
    comments = match_comments(posts, aliases)
    ranking = build_ranking(comments, staff, schedule)

    fetched = week.get("fetched_at") or roster.get("fetched_at") or ""
    now = datetime.now(JST)
    return {
        "shop_id": shop_id,
        "shop": {
            "name": meta["name"],
            "area": meta["area"],
            "official": meta["official"],
            "staff": meta["staff"],
            "weekly": meta["weekly"],
            "bakusai": meta["bakusai"],
        },
        "updated_at": now.strftime("%Y-%m-%d %H:%M JST"),
        "source_fetched_at": fetched,
        "note": (
            "出勤・在籍は風俗情報サイト公開データ。"
            "爆サイは収集済み公開レスをキャスト名キーワードで突き合わせ。"
            f"posts={len(posts)} → hits={len(comments)}。"
            "ランキングは本文キーワード極性（高評価APIは未取得）。"
        ),
        "aliases": aliases,
        "ranking_method": {
            "votes": "未取得（ローカル一括取り込み時はスキップ）",
            "heuristic": "本文に対する日本語キーワード極性",
            "prefer": "heuristic",
        },
        "stats": {
            "posts": len(posts),
            "comment_hits": len(comments),
            "schedule_girls": len(schedule),
            "staff": len(staff),
            "week_reported_hits": week.get("total_comment_hits"),
            "roster_reported_hits": roster.get("total_comment_hits"),
        },
        "schedule": schedule,
        "staff": staff,
        "comments": comments,
        "ranking": ranking,
    }


def write_shops_index() -> None:
    shops_src = DATA / "shops.json"
    if not shops_src.is_file():
        return
    raw = load_json(shops_src)
    slim = []
    for s in raw:
        slim.append(
            {
                "id": s["id"],
                "name": s.get("name") or s.get("short_name"),
                "short_name": s.get("short_name") or s.get("name"),
                "area": s.get("area") or "",
                "data_file": f"{s['id']}.json",
            }
        )
    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    (DOCS_DATA / "shops.json").write_text(
        json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--shop",
        action="append",
        dest="shops",
        help="shop id (repeatable). default: all known",
    )
    args = parser.parse_args()
    shop_ids = args.shops or list(SHOP_META.keys())

    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    write_shops_index()

    for shop_id in shop_ids:
        if shop_id not in SHOP_META:
            raise SystemExit(f"unknown shop: {shop_id}")
        payload = build_shop(shop_id)
        out = DOCS_DATA / f"{shop_id}.json"
        out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        # bra は従来パス app.json も更新
        if shop_id == "bra":
            (DOCS_DATA / "app.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
        st = payload["stats"]
        print(
            f"wrote {out.name} schedule={st['schedule_girls']} staff={st['staff']} "
            f"comments={st['comment_hits']} ranking={len(payload['ranking'])}"
        )


if __name__ == "__main__":
    main()
