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

from shops_lib import docs_shops_index, load_shop_map, load_shops
from sync_web_data import (
    ALIASES as BASE_ALIASES,
    NEG_KEYWORDS,
    POS_KEYWORDS,
    build_ranking,
    heuristic_polarity,
    localize_photos,
)

SUMMARY_MIN_COMMENTS = 100
SUMMARY_MAX_POINTS = 6
SUMMARY_SNIP_LEN = 72

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DOCS_DATA = ROOT / "docs" / "data"
JST = timezone(timedelta(hours=9))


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


def load_extra_aliases(shop_id: str) -> dict[str, list[str]]:
    """data/{shop}/extra_aliases.json（前店名の源氏名など）を読む。"""
    path = DATA / shop_id / "extra_aliases.json"
    if not path.is_file():
        return {}
    raw = load_json(path)
    out: dict[str, list[str]] = {}
    for key, val in raw.items():
        if str(key).startswith("_"):
            continue
        if isinstance(val, list):
            out[str(key)] = [str(x) for x in val if x]
    return out


def build_aliases(roster: dict, shop_id: str = "") -> dict[str, list[str]]:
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
    if shop_id:
        for name, kws in load_extra_aliases(shop_id).items():
            prev = aliases.get(name) or [name]
            merged = list(prev)
            for item in kws:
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


def _snip(text: str, limit: int = SUMMARY_SNIP_LEN) -> str:
    body = re.sub(r"\s+", " ", (text or "").strip())
    if len(body) <= limit:
        return body
    return body[: limit - 1] + "…"


def _top_counts(counter: dict[str, int], limit: int = SUMMARY_MAX_POINTS) -> list[dict]:
    rows = sorted(counter.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))
    return [{"term": term, "count": count} for term, count in rows[:limit] if count > 0]


def refine_keyword_hits(
    hits: list[str],
    text: str,
    protect_names: list[str],
) -> list[str]:
    """キャスト名の一部分（例: ハイビスカス内の「カス」）を極性ヒットから除外する。"""
    if not hits:
        return []
    out: list[str] = []
    for word in hits:
        shadowed = False
        for name in protect_names:
            if word != name and word in name and name in (text or ""):
                shadowed = True
                break
        if not shadowed:
            out.append(word)
    return out


def summarize_cast_comments(
    comments: list[dict],
    *,
    cast_name: str = "",
    protect_names: list[str] | None = None,
) -> dict | None:
    """コメントが多いキャスト向けに良い点・悪い点を集約する。"""
    if len(comments) < SUMMARY_MIN_COMMENTS:
        return None

    pos_counter: dict[str, int] = {}
    neg_counter: dict[str, int] = {}
    good_snips: list[dict] = []
    bad_snips: list[dict] = []
    pos_n = neg_n = neu_n = 0

    protect = list(protect_names or [])
    if cast_name and cast_name not in protect:
        protect.append(cast_name)

    for c in comments:
        body_raw = c.get("body") or ""
        blob = f"{body_raw}\n{c.get('quote') or ''}"
        heur = c.get("heuristic") or heuristic_polarity(body_raw)
        pos_hits = refine_keyword_hits(list(heur.get("pos_hits") or []), blob, protect)
        neg_hits = refine_keyword_hits(list(heur.get("neg_hits") or []), blob, protect)
        for word in pos_hits:
            pos_counter[word] = pos_counter.get(word, 0) + 1
        for word in neg_hits:
            neg_counter[word] = neg_counter.get(word, 0) + 1

        # 表示用スコアも名前影の誤ヒットを除いて再計算
        score = len(pos_hits) - len(neg_hits)
        if score > 0:
            pos_n += 1
        elif score < 0:
            neg_n += 1
        else:
            neu_n += 1

        body = _snip(body_raw)
        if not body:
            continue
        row = {
            "res": c.get("res"),
            "score": score,
            "text": body,
            "datetime": c.get("datetime") or "",
            "thread_url": c.get("thread_url") or "",
        }
        if score > 0:
            good_snips.append(row)
        elif score < 0:
            bad_snips.append(row)

    good_snips.sort(key=lambda r: -int(r["score"]))
    bad_snips.sort(key=lambda r: int(r["score"]))

    good_top = _top_counts(pos_counter)
    bad_top = _top_counts(neg_counter)
    good_points = [f"{t['term']}（{t['count']}件）" for t in good_top]
    bad_points = [f"{t['term']}（{t['count']}件）" for t in bad_top]
    # fallback: still show snips even when keyword hits are sparse
    if not good_points and good_snips:
        good_points = [f"好意的な言及（{pos_n}件）"]
    if not bad_points and bad_snips:
        bad_points = [f"否定的な言及（{neg_n}件）"]

    total = len(comments)
    if pos_n >= max(3, neg_n * 2):
        tone = "好評寄り"
    elif neg_n >= max(3, pos_n * 2):
        tone = "厳しい声が目立つ"
    elif pos_n or neg_n:
        tone = "賛否あり"
    else:
        tone = "言及は控えめ"

    appeal = "、".join(t["term"] for t in good_top[:4]) or "目立つアピール語は少ない"
    caution = "、".join(t["term"] for t in bad_top[:3]) or "目立つ注意点は少ない"
    lead = (
        f"{tone}。"
        f"コメント{total}件のうち良い傾向{pos_n}・悪い傾向{neg_n}・中立{neu_n}。"
        f"アピールは「{appeal}」。注意点は「{caution}」。"
    )

    def _episode(row: dict) -> dict:
        return {
            "res": row.get("res"),
            "score": row.get("score"),
            "text": row.get("text") or "",
            "datetime": row.get("datetime") or "",
            "thread_url": row.get("thread_url") or "",
        }

    # attach thread_url onto snips from original comments when present
    by_res = {
        c.get("res"): c
        for c in comments
        if c.get("res") is not None
    }
    for row in good_snips + bad_snips:
        src = by_res.get(row.get("res")) or {}
        row["thread_url"] = src.get("thread_url") or ""

    return {
        "comment_count": total,
        "threshold": SUMMARY_MIN_COMMENTS,
        "pos": pos_n,
        "neg": neg_n,
        "neu": neu_n,
        "tone": tone,
        "lead": lead,
        "appeal_points": good_points,
        "caution_points": bad_points,
        "good_points": good_points,
        "bad_points": bad_points,
        "good_examples": [_episode(r) for r in good_snips[:4]],
        "bad_examples": [_episode(r) for r in bad_snips[:4]],
        "method": (
            "本文キーワード極性の集計（"
            + "/".join(POS_KEYWORDS[:3])
            + " … 対 "
            + "/".join(NEG_KEYWORDS[:3])
            + " …）。100件超のみ表示。"
        ),
    }


def build_summaries(
    comments: list[dict],
    protect_names: list[str] | None = None,
) -> dict[str, dict]:
    buckets: dict[str, list[dict]] = {}
    for c in comments:
        for name in c.get("names") or []:
            buckets.setdefault(name, []).append(c)
    protect = protect_names or sorted(buckets.keys())
    out: dict[str, dict] = {}
    for name, rows in buckets.items():
        summary = summarize_cast_comments(
            rows, cast_name=name, protect_names=protect
        )
        if summary:
            out[name] = summary
    return out


def build_shop(shop_id: str, meta: dict | None = None) -> dict:
    shops = load_shop_map()
    if meta is None:
        if shop_id not in shops:
            raise SystemExit(
                f"unknown shop: {shop_id} (add it to data/shops.json first)"
            )
        meta = shops[shop_id]
    shop_dir = DATA / meta["data_dir"]
    week = load_json(shop_dir / "week.json")
    roster = load_json(shop_dir / "roster.json")
    posts_payload = load_json(shop_dir / "posts.json")
    posts = posts_payload.get("posts") or []

    schedule = localize_photos(
        schedule_from_week(week),
        prefix=meta["photo_prefix"],
        referer=meta["weekly_url"],
    )
    staff = localize_photos(
        staff_from_roster(roster),
        prefix=meta["staff_photo_prefix"],
        referer=meta.get("staff_url") or meta["weekly_url"],
    )
    # Prefer weekly local photos on staff rows when roster download failed
    by_name = {g["name"]: g for g in schedule}
    for row in staff:
        weekly = by_name.get(row["name"])
        if weekly and weekly.get("photo") and (
            not row.get("photo") or str(row["photo"]).startswith("http")
        ):
            row["photo"] = weekly["photo"]

    aliases = build_aliases(roster, shop_id=shop_id)
    comments = match_comments(posts, aliases)
    ranking = build_ranking(comments, staff, schedule)
    protect = sorted({*(aliases.keys()), *(g.get("name") or "" for g in staff + schedule)})
    protect = [n for n in protect if n]
    summaries = build_summaries(comments, protect_names=protect)

    fetched = week.get("fetched_at") or roster.get("fetched_at") or ""
    now = datetime.now(JST)
    return {
        "shop_id": shop_id,
        "shop": {
            "name": meta["name"],
            "area": meta["area"],
            "official": meta["official"],
            "staff": meta["staff_url"],
            "weekly": meta["weekly_url"],
            "bakusai": meta["bakusai_start_url"],
            "search_placeholders": list(meta.get("search_placeholders") or []),
        },
        "updated_at": now.strftime("%Y-%m-%d %H:%M JST"),
        "source_fetched_at": fetched,
        "note": (
            "出勤・在籍は風俗情報サイト公開データ。"
            "爆サイは収集済み公開レスをキャスト名キーワードで突き合わせ。"
            f"posts={len(posts)} → hits={len(comments)}。"
            "ランキングは本文キーワード極性（高評価APIは未取得）。"
            f"コメント{SUMMARY_MIN_COMMENTS}件超は良い点・悪い点の要約を付与。"
        ),
        "aliases": aliases,
        "ranking_method": {
            "votes": "未取得（ローカル一括取り込み時はスキップ）",
            "heuristic": "本文に対する日本語キーワード極性",
            "prefer": "heuristic",
        },
        "summary_threshold": SUMMARY_MIN_COMMENTS,
        "stats": {
            "posts": len(posts),
            "comment_hits": len(comments),
            "schedule_girls": len(schedule),
            "staff": len(staff),
            "week_reported_hits": week.get("total_comment_hits"),
            "roster_reported_hits": roster.get("total_comment_hits"),
            "summaries": len(summaries),
        },
        "schedule": schedule,
        "staff": staff,
        "comments": comments,
        "ranking": ranking,
        "summaries": summaries,
    }


def write_shops_index() -> None:
    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    slim = docs_shops_index()
    (DOCS_DATA / "shops.json").write_text(
        json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--shop",
        action="append",
        dest="shops",
        help="shop id (repeatable). default: all in data/shops.json",
    )
    args = parser.parse_args()
    registry = load_shop_map()
    shop_ids = args.shops or [s["id"] for s in load_shops()]

    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    write_shops_index()

    for shop_id in shop_ids:
        if shop_id not in registry:
            raise SystemExit(
                f"unknown shop: {shop_id} (add it with scripts/add_shop.py)"
            )
        payload = build_shop(shop_id, registry[shop_id])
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
