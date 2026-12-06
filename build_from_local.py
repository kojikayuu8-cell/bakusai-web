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

SUMMARY_MIN_COMMENTS = 0  # 全キャストにリードを付ける
SUMMARY_RICH_THRESHOLD = 100  # これ以上で詳細キーワード要約を厚くする
SUMMARY_MAX_POINTS = 6
SUMMARY_SNIP_LEN = 72

# 出身・国籍っぽい表現（「スタイル」内のタイ等は除外）
ORIGIN_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"ベトナム|越南|ベトナム人|ベトナム娘"), "ベトナム"),
    (re.compile(r"タイ人|タイ出身|タイ娘|タイの子|タイ美女|タイ系"), "タイ"),
    (re.compile(r"韓国|コリア|韓流"), "韓国"),
    (re.compile(r"中国|大陸|上海|北京"), "中国"),
    (re.compile(r"台湾|台北"), "台湾"),
    (re.compile(r"フィリピン|ピノイ"), "フィリピン"),
    (re.compile(r"ロシア"), "ロシア"),
    (re.compile(r"ウクライナ"), "ウクライナ"),
    (re.compile(r"ハーフ"), "ハーフ"),
]

PROFILE_TRAITS = [
    "色白",
    "黒髪",
    "金髪",
    "スレンダー",
    "細身",
    "低身長",
    "長身",
    "巨乳",
    "美乳",
    "貧乳",
    "ロリ",
    "ギャル",
    "清楚",
    "癒し",
    "可愛い",
    "かわいい",
]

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
                    "status": str(d.get("status") or "").strip(),
                }
            )
        girls.append(
            {
                "name": g.get("name") or "",
                "age": str(g.get("age") or ""),
                "photo": g.get("photo_url") or "",
                "week": days,
                "status_today": str(g.get("status") or "").strip(),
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
                "copy": g.get("copy") or "",
                "labels": list(g.get("labels") or []),
                "photo": g.get("photo_url") or "",
                "schedule_today": normalize_time(g.get("today") or g.get("working")),
                "status_today": str(g.get("status") or "").strip(),
                "official_href": g.get("girl_url") or "",
            }
        )
    return staff


def apply_attendance_status(
    schedule: list[dict],
    staff: list[dict],
    attendance: dict | None,
) -> None:
    """当日出勤ページの status（満員御礼など）を週次・在籍行へ反映。"""
    if not attendance:
        return
    by_name = {
        (g.get("name") or "").strip(): g
        for g in (attendance.get("girls") or [])
        if (g.get("name") or "").strip()
    }
    if not by_name:
        return

    now = datetime.now(JST)
    today_keys = {
        f"{now.month}/{now.day:02d}",
        f"{now.month}/{now.day}",
        f"{now.month:02d}/{now.day:02d}",
    }

    def patch_today_row(week_days: list[dict], status: str, working: str) -> None:
        if not week_days:
            return
        target = None
        for day in week_days:
            date = str(day.get("date") or "")
            if any(date.startswith(k) or k in date for k in today_keys):
                target = day
                break
        if target is None and week_days:
            # 日付が取れないときは先頭枠を当日扱いにしない（誤表示防止）
            return
        if status and not (target.get("status") or "").strip():
            target["status"] = status
        if working and working != "—" and (
            not target.get("time") or target.get("time") == "—"
        ):
            target["time"] = working

    for g in schedule:
        att = by_name.get(g.get("name") or "")
        if not att:
            continue
        st = str(att.get("status") or "").strip()
        working = normalize_time(att.get("working"))
        if st:
            g["status_today"] = st
        if working and working != "—":
            pass
        patch_today_row(g.get("week") or [], st, working if working != "—" else "")

    for row in staff:
        att = by_name.get(row.get("name") or "")
        if not att:
            continue
        st = str(att.get("status") or "").strip()
        if st:
            row["status_today"] = st
        working = normalize_time(att.get("working") or att.get("today"))
        if working and working != "—":
            row["schedule_today"] = working


def parse_body_size(size: str) -> dict[str, str]:
    """T160 85(C)-53-84 形式から身長・カップ・巨乳ラベルを取る。"""
    text = size or ""
    out: dict[str, str] = {}
    hm = re.search(r"[TtＴｔ]?(\d{2,3})", text)
    if hm:
        out["height"] = f"T{hm.group(1)}"
    cm = re.search(r"\(([A-Ka-k])\)", text)
    if cm:
        cup = cm.group(1).upper()
        out["cup"] = f"{cup}カップ"
        order = "ABCDEFGHIJ"
        idx = order.find(cup)
        if idx >= order.find("E"):
            out["bust"] = "巨乳"
        elif idx >= order.find("D"):
            out["bust"] = "美乳寄り"
        elif idx >= 0 and idx <= order.find("B"):
            out["bust"] = "控えめバスト"
    return out


def detect_origin(*blobs: str) -> str:
    text = "\n".join(b for b in blobs if b)
    if not text:
        return ""
    for pat, label in ORIGIN_RULES:
        if pat.search(text):
            return label
    return ""


def profile_feature_points(person: dict, comments: list[dict] | None = None) -> list[str]:
    """出身国・巨乳・身長など、リード用の特徴チップ。"""
    points: list[str] = []
    age = str(person.get("age") or "").strip()
    if age:
        points.append(f"{age}歳")

    size_bits = parse_body_size(person.get("size") or "")
    if size_bits.get("height"):
        points.append(size_bits["height"])
    if size_bits.get("cup"):
        points.append(size_bits["cup"])
    if size_bits.get("bust"):
        points.append(size_bits["bust"])

    copy = person.get("copy") or ""
    labels = " ".join(person.get("labels") or [])
    comment_blob = "\n".join(
        f"{c.get('body') or ''}\n{c.get('quote') or ''}" for c in (comments or [])[:80]
    )
    origin = detect_origin(copy, labels, comment_blob)
    if origin:
        points.append(f"{origin}出身" if origin != "ハーフ" else "ハーフ")

    for trait in PROFILE_TRAITS:
        if trait in copy or trait in labels:
            if trait not in points and trait not in {size_bits.get("bust", "")}:
                points.append(trait)

    # コピー自体も短ければアピールとして残す
    clean_copy = re.sub(r"[♡♥★☆\s]+", " ", copy).strip(" 。．")
    if clean_copy and len(clean_copy) <= 24 and clean_copy not in points:
        points.append(clean_copy)

    # 重複除去（順序維持）
    seen: set[str] = set()
    out: list[str] = []
    for p in points:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out[:10]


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


def kana_to_hiragana(text: str) -> str:
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        else:
            out.append(ch)
    return "".join(out)


# ひらがな2文字略は口語と衝突しやすいので自動付与しない
HIRA_SHORT_BLOCKLIST = {
    "あい",
    "あお",
    "あざ",
    "ある",
    "いえ",
    "いま",
    "おり",
    "かえ",
    "から",
    "きれ",
    "くろ",
    "こと",
    "これ",
    "さあ",
    "さく",
    "した",
    "じゃ",
    "すい",
    "すぐ",
    "せつ",
    "それ",
    "ため",
    "つき",
    "とき",
    "どこ",
    "なの",
    "なり",
    "のー",
    "はい",
    "はる",
    "ふく",
    "ぷろ",
    "ほど",
    "また",
    "まだ",
    "まり",
    "みめ",
    "もの",
    "やめ",
    "よう",
    "らん",
    "りな",
    "りん",
    "ろー",
    "がー",
    "まー",
}


def add_abbreviation_aliases(aliases: dict[str, list[str]]) -> dict[str, list[str]]:
    """長い源氏名の先頭2文字略（ハナミズキ→ハナ/はな）を一意なときだけ足す。"""
    from collections import Counter

    roster_names = [n for n in aliases.keys() if n]
    candidates: dict[str, str] = {}
    for name in roster_names:
        if len(name) < 3:
            continue
        short = name[:2]
        if not short or short == name:
            continue
        candidates[name] = short

    counts = Counter(candidates.values())
    claimed: set[str] = set()
    for name, kws in aliases.items():
        for kw in kws or []:
            if kw and len(kw) <= 2:
                claimed.add(kw)
                claimed.add(kana_to_hiragana(kw))

    for name, short in sorted(candidates.items(), key=lambda x: (-len(x[0]), x[0])):
        if counts[short] != 1:
            continue
        hira = kana_to_hiragana(short)
        if short in aliases and short != name:
            continue
        if short in claimed or hira in claimed:
            continue
        extras = [short]
        if hira != short and hira not in HIRA_SHORT_BLOCKLIST:
            extras.append(hira)
        merged = list(aliases.get(name) or [name])
        for item in extras:
            if item and item not in merged:
                merged.append(item)
            claimed.add(item)
            claimed.add(kana_to_hiragana(item))
        aliases[name] = merged
    return aliases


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
    return add_abbreviation_aliases(aliases)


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


def alias_in_text(alias: str, text: str) -> bool:
    """短い別名の部分一致誤爆を抑えたキャスト言及判定。"""
    kw = (alias or "").strip()
    blob = text or ""
    if not kw or not blob:
        return False
    if len(kw) <= 2:
        # 前後が単語的に切れているときだけ（「あい」が「あいみ」に食われない）
        return (
            re.search(
                rf"(?<![ぁ-んァ-ヶー一-龥A-Za-z0-9]){re.escape(kw)}(?![ぁ-んァ-ヶー一-龥A-Za-z0-9])",
                blob,
            )
            is not None
        )
    return kw in blob


def comment_about_cast(
    comment: dict,
    cast_name: str,
    aliases: list[str] | None = None,
) -> bool:
    """詳細エピソード用: 本文がそのキャスト本人についているか。"""
    name = (cast_name or "").strip()
    if not name:
        return False
    aliases = [a for a in (aliases or []) if a]
    keys = []
    for a in [name, *aliases]:
        if a and a not in keys:
            keys.append(a)
    keys.sort(key=len, reverse=True)

    body = comment.get("body") or ""
    quote = comment.get("quote") or ""
    names = list(comment.get("names") or [])

    body_hit = any(alias_in_text(a, body) for a in keys)
    if body_hit:
        return True

    # 短い返信で names が本人のみなら採用（>>番号だけの追記など）
    if names == [name] and body.strip():
        return True

    # 引用にだけ名前がある長文は、本人ネタではないことが多いので除外
    quote_hit = any(alias_in_text(a, quote) for a in keys)
    if quote_hit and names == [name] and len(body) <= 40:
        return True
    return False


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
            if alias_in_text(kw, blob):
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
                "source": "bakusai",
            }
        )
    return out


def _compact_name(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").strip())


def resolve_osusumejou_name(raw: str, aliases: dict[str, list[str]]) -> str:
    """オススメ嬢のキャスト名を在籍 aliases の canon に寄せる。"""
    name = (raw or "").strip()
    if not name:
        return ""
    compact = _compact_name(name)
    # exact / compact match on canon
    for canon in aliases:
        if canon == name or _compact_name(canon) == compact:
            return canon
    # keyword / alias match
    for canon, kws in aliases.items():
        for kw in kws or []:
            if not kw:
                continue
            if kw == name or _compact_name(kw) == compact:
                return canon
            # 浅倉 ↔ 浅倉（?）
            base = re.sub(r"[（(].*?[）)]", "", canon).strip()
            if base and (_compact_name(base) == compact or base == name):
                return canon
    return name


def load_osusumejou_comments(
    shop_id: str, aliases: dict[str, list[str]]
) -> list[dict]:
    """data/{shop}/osusumejou.json の公開リードを comments 形式へ。"""
    path = DATA / shop_id / "osusumejou.json"
    if not path.is_file():
        return []
    try:
        payload = load_json(path)
    except Exception:
        return []
    out: list[dict] = []
    for girl in payload.get("girls") or []:
        raw_name = (girl.get("name") or "").strip()
        canon = resolve_osusumejou_name(raw_name, aliases) or raw_name
        staff_url = girl.get("staff_url") or payload.get("source_url") or ""
        for rev in girl.get("reviews") or []:
            body = (rev.get("body") or "").strip()
            if not body:
                continue
            if rev.get("truncated"):
                body = body.rstrip("…。.") + "…"
            heur = heuristic_polarity(body)
            pol = int(heur["polarity"])
            detail_id = rev.get("detail_id") or ""
            thread_url = rev.get("list_url") or staff_url
            out.append(
                {
                    "res": detail_id or None,
                    "datetime": rev.get("datetime") or "",
                    "thread_title": f"オススメ嬢｜{raw_name}",
                    "thread_url": thread_url,
                    "tid": str(detail_id or girl.get("staff_id") or ""),
                    "body": body,
                    "quote": "",
                    "names": [canon] if canon else [],
                    "good": None,
                    "bad": None,
                    "heuristic": heur,
                    "score": pol,
                    "score_method": "heuristic",
                    "pos": 1 if pol > 0 else 0,
                    "neg": 1 if pol < 0 else 0,
                    "source_file": "osusumejou.json",
                    "source": "osusumejou",
                    "author": rev.get("nickname") or "",
                }
            )
    return out


def _snip(text: str, limit: int = SUMMARY_SNIP_LEN) -> str:
    body = re.sub(r"\s+", " ", (text or "").strip())
    if len(body) <= limit:
        return body
    return body[: limit - 1] + "…"


def _snip_around_cast(
    text: str,
    aliases: list[str],
    limit: int = SUMMARY_SNIP_LEN,
) -> str:
    """エピソード用: キャスト名が見える位置を優先して切り出す。"""
    body = re.sub(r"\s+", " ", (text or "").strip())
    if not body:
        return ""
    if len(body) <= limit:
        return body
    keys = sorted({a for a in aliases if a}, key=len, reverse=True)
    hit_at = -1
    hit_len = 0
    for a in keys:
        if len(a) <= 2:
            m = re.search(
                rf"(?<![ぁ-んァ-ヶー一-龥A-Za-z0-9]){re.escape(a)}(?![ぁ-んァ-ヶー一-龥A-Za-z0-9])",
                body,
            )
            if m:
                hit_at = m.start()
                hit_len = len(a)
                break
        else:
            idx = body.find(a)
            if idx >= 0:
                hit_at = idx
                hit_len = len(a)
                break
    if hit_at < 0:
        return body[: limit - 1] + "…"
    # 名前を中央付近に残す
    left = max(0, hit_at - max(8, (limit - hit_len) // 3))
    chunk = body[left : left + limit]
    if left > 0:
        chunk = "…" + chunk[1:]
    if left + limit < len(body):
        chunk = chunk[:-1] + "…"
    return chunk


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
    person: dict | None = None,
    aliases: list[str] | None = None,
) -> dict:
    """在籍プロフィール＋コメントからリード／詳細要約を作る（件数問わず）。"""
    pos_counter: dict[str, int] = {}
    neg_counter: dict[str, int] = {}
    good_snips: list[dict] = []
    bad_snips: list[dict] = []
    pos_n = neg_n = neu_n = 0

    protect = list(protect_names or [])
    if cast_name and cast_name not in protect:
        protect.append(cast_name)
    alias_list = list(aliases or [])
    if cast_name and cast_name not in alias_list:
        alias_list = [cast_name, *alias_list]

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

        score = len(pos_hits) - len(neg_hits)
        if score > 0:
            pos_n += 1
        elif score < 0:
            neg_n += 1
        else:
            neu_n += 1

        # 詳細エピソードは本文にキャスト名／別名が出るものだけ
        body_mentions = any(alias_in_text(a, body_raw) for a in alias_list)
        if not body_mentions:
            continue
        body = _snip_around_cast(body_raw, alias_list)
        if not body:
            continue
        # 切り出し後も名前が見えることを保証
        if not any(alias_in_text(a, body) for a in alias_list):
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
    if not good_points and good_snips:
        good_points = [f"好意的な言及（{pos_n}件）"]
    if not bad_points and bad_snips:
        bad_points = [f"否定的な言及（{neg_n}件）"]

    total = len(comments)
    profile_points = profile_feature_points(person or {}, comments)

    if total == 0:
        tone = "プロフィールのみ"
    elif total < SUMMARY_RICH_THRESHOLD:
        if pos_n >= max(2, neg_n * 2):
            tone = "好評の芽あり"
        elif neg_n >= max(2, pos_n * 2):
            tone = "注意の声あり"
        elif pos_n or neg_n:
            tone = "コメント少なめ・賛否あり"
        else:
            tone = "コメント少なめ"
    elif pos_n >= max(3, neg_n * 2):
        tone = "好評寄り"
    elif neg_n >= max(3, pos_n * 2):
        tone = "厳しい声が目立つ"
    elif pos_n or neg_n:
        tone = "賛否あり"
    else:
        tone = "言及は控えめ"

    feature_txt = "、".join(profile_points[:6]) or "公開プロフィールは少なめ"
    if total == 0:
        lead = f"{tone}。特徴は「{feature_txt}」。爆サイコメントはまだ取り込めていません。"
    elif total < SUMMARY_RICH_THRESHOLD:
        appeal = "、".join(t["term"] for t in good_top[:3])
        caution = "、".join(t["term"] for t in bad_top[:2])
        bits = [f"{tone}。特徴は「{feature_txt}」。コメント{total}件。"]
        if appeal:
            bits.append(f"アピールは「{appeal}」。")
        if caution:
            bits.append(f"注意点は「{caution}」。")
        lead = "".join(bits)
    else:
        appeal = "、".join(t["term"] for t in good_top[:4]) or "目立つアピール語は少ない"
        caution = "、".join(t["term"] for t in bad_top[:3]) or "目立つ注意点は少ない"
        lead = (
            f"{tone}。特徴は「{feature_txt}」。"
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

    by_res = {
        c.get("res"): c
        for c in comments
        if c.get("res") is not None
    }
    for row in good_snips + bad_snips:
        src = by_res.get(row.get("res")) or {}
        if not row.get("thread_url"):
            row["thread_url"] = src.get("thread_url") or ""

    # 件数少なめでも特徴チップはアピール側へ
    appeal_points = list(dict.fromkeys(profile_points + good_points))[:SUMMARY_MAX_POINTS]
    caution_points = bad_points[:SUMMARY_MAX_POINTS]

    return {
        "comment_count": total,
        "threshold": SUMMARY_RICH_THRESHOLD,
        "pos": pos_n,
        "neg": neg_n,
        "neu": neu_n,
        "tone": tone,
        "lead": lead,
        "profile_points": profile_points,
        "appeal_points": appeal_points,
        "caution_points": caution_points,
        "good_points": good_points,
        "bad_points": bad_points,
        "good_examples": [_episode(r) for r in good_snips[:4]],
        "bad_examples": [_episode(r) for r in bad_snips[:4]],
        "method": (
            "在籍プロフィール（年齢・サイズ・キャッチ）と本文キーワード極性の集計。"
            f"詳細エピソードはコメントがある場合に表示（目安{SUMMARY_RICH_THRESHOLD}件超で厚め）。"
        ),
    }


def build_summaries(
    comments: list[dict],
    protect_names: list[str] | None = None,
    staff: list[dict] | None = None,
    aliases: dict[str, list[str]] | None = None,
) -> dict[str, dict]:
    buckets: dict[str, list[dict]] = {}
    for c in comments:
        for name in c.get("names") or []:
            buckets.setdefault(name, []).append(c)
    staff_by_name = {
        (p.get("name") or ""): p for p in (staff or []) if p.get("name")
    }
    alias_map = aliases or {}
    names = sorted(set(buckets.keys()) | set(staff_by_name.keys()))
    protect = protect_names or names
    out: dict[str, dict] = {}
    for name in names:
        if not name:
            continue
        out[name] = summarize_cast_comments(
            buckets.get(name) or [],
            cast_name=name,
            protect_names=protect,
            person=staff_by_name.get(name) or {"name": name},
            aliases=alias_map.get(name) or [name],
        )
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
    attendance = None
    attendance_path = shop_dir / "attendance.json"
    if attendance_path.is_file():
        try:
            attendance = load_json(attendance_path)
        except Exception:
            attendance = None
    apply_attendance_status(schedule, staff, attendance)
    # Prefer weekly local photos on staff rows when roster download failed
    by_name = {g["name"]: g for g in schedule}
    for row in staff:
        weekly = by_name.get(row["name"])
        if weekly and weekly.get("photo") and (
            not row.get("photo") or str(row["photo"]).startswith("http")
        ):
            row["photo"] = weekly["photo"]

    aliases = build_aliases(roster, shop_id=shop_id)
    bakusai_comments = match_comments(posts, aliases)
    oj_comments = load_osusumejou_comments(shop_id, aliases)
    comments = bakusai_comments + oj_comments
    ranking = build_ranking(comments, staff, schedule)
    protect = sorted({*(aliases.keys()), *(g.get("name") or "" for g in staff + schedule)})
    protect = [n for n in protect if n]
    summaries = build_summaries(
        comments,
        protect_names=protect,
        staff=staff,
        aliases=aliases,
    )

    fetched = week.get("fetched_at") or roster.get("fetched_at") or ""
    now = datetime.now(JST)
    note = (
        "出勤・在籍は風俗情報サイト公開データ。"
        "爆サイは収集済み公開レスをキャスト名キーワードで突き合わせ。"
        f"posts={len(posts)} → bakusai_hits={len(bakusai_comments)}。"
    )
    if oj_comments:
        note += f"オススメ嬢公開リード={len(oj_comments)}件をマージ。"
    note += (
        "ランキングは本文キーワード極性（高評価APIは未取得）。"
        "在籍全員にプロフィール／コメントのリード要約を付与。"
    )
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
        "note": note,
        "aliases": aliases,
        "ranking_method": {
            "votes": "未取得（ローカル一括取り込み時はスキップ）",
            "heuristic": "本文に対する日本語キーワード極性",
            "prefer": "heuristic",
        },
        "summary_threshold": SUMMARY_RICH_THRESHOLD,
        "stats": {
            "posts": len(posts),
            "comment_hits": len(comments),
            "bakusai_hits": len(bakusai_comments),
            "osusumejou_hits": len(oj_comments),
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
        oj = st.get("osusumejou_hits") or 0
        print(
            f"wrote {out.name} schedule={st['schedule_girls']} staff={st['staff']} "
            f"comments={st['comment_hits']} (bakusai={st.get('bakusai_hits')} "
            f"osusumejou={oj}) ranking={len(payload['ranking'])}"
        )


if __name__ == "__main__":
    main()
