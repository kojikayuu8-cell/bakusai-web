#!/usr/bin/env python3
"""週間出勤・公式在籍・result_*.txt から docs/data/app.json を作る。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
WEB_DATA = ROOT / "docs" / "data" / "app.json"
PHOTOS_DIR = ROOT / "docs" / "assets" / "photos"
WEEKLY_URL = "https://fujoho.jp/index.php?p=shop_info_weekly&id=62918&h=ON"
STAFF_URL = "https://www.mybra-dh.com/staff.html"
RATING_LIST_URL = "https://bakusai.com/rating_list/"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
ALIASES = {
    "みれ": ["みれ", "ミレ", "みれちゃん", "ミレちゃん"],
    "さな": ["さな", "サナ"],
    "ゆゆ": ["ゆゆ", "ユユ"],
    "ろい": ["ろい", "ロイ"],
    "らむ": ["らむ", "ラム"],
}
JST = timezone(timedelta(hours=9))

# 風俗レビュー寄り・粗めの極性辞書（説明可能なキーワード一致）
POS_KEYWORDS = [
    "また行きたい",
    "また行く",
    "最高すぎ",
    "神対応",
    "おすすめ",
    "オススメ",
    "癒された",
    "癒される",
    "悪くない",
    "よかった",
    "良かった",
    "可愛い",
    "かわいい",
    "きれい",
    "綺麗",
    "美人",
    "素敵",
    "満足",
    "最高",
    "神嬢",
    "神",
    "天使",
    "リピ",
    "好き",
    "良い",
    "いい子",
    "上手",
    "うまい",
]
NEG_KEYWORDS = [
    "二度と行かない",
    "二度と",
    "態度悪い",
    "地雷嬢",
    "最悪",
    "ひどい",
    "酷い",
    "微妙",
    "残念",
    "地雷",
    "ダメ",
    "だめ",
    "無理",
    "嫌い",
    "詐欺",
    "ぼったくり",
    "冷たい",
    "無視",
    "逃げ",
    "カス",
    "くそ",
    "クソ",
    "臭い",
    "きもい",
    "キモい",
    "ブス",
    "雑",
    "荒い",
    "苦戦",
]


def safe_filename(index: int, name: str, url: str, prefix: str = "") -> str:
    """Build a repo-safe relative photo filename like 02_みれ.jpg."""
    cleaned = re.sub(r"[^\w\u3040-\u30ff\u4e00-\u9fff\-]+", "_", name, flags=re.UNICODE)
    cleaned = cleaned.strip("_") or "cast"
    ext = ".jpg"
    lower = url.lower().split("?", 1)[0]
    for candidate in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        if lower.endswith(candidate):
            ext = ".jpg" if candidate == ".jpeg" else candidate
            break
    head = f"{prefix}{index:02d}" if prefix else f"{index:02d}"
    return f"{head}_{cleaned}{ext}"


def download_photo(url: str, dest: Path, referer: str = WEEKLY_URL) -> bool:
    """Download a cast thumbnail into dest. Returns True on success."""
    if not url or not url.startswith("http"):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": UA, "Referer": referer},
            timeout=40,
        )
        resp.raise_for_status()
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "image" not in ctype and not resp.content[:3]:
            print(f"skip non-image {url!r} content-type={ctype!r}")
            return False
        dest.write_bytes(resp.content)
        print(f"photo {dest.relative_to(ROOT)} ({len(resp.content)} bytes)")
        return True
    except Exception as exc:  # noqa: BLE001 — keep sync going for other girls
        print(f"photo failed {url!r}: {exc}")
        return False


def existing_local_photo_by_name(name: str, prefix: str = "") -> str:
    """Reuse a same-shop local photo whose filename contains the cast name.

    Filenames look like ``02_みれ``, ``s03_ももえ``, ``k25_ザクロ``.
    Matching is scoped by ``prefix`` so shops that share a cast name
    (e.g. あやめ / 飾り窓の「ザクロ」) do not reuse each other's photos.
    """
    if not PHOTOS_DIR.is_dir():
        return ""
    cleaned = re.sub(r"[^\w\u3040-\u30ff\u4e00-\u9fff\-]+", "_", name, flags=re.UNICODE)
    cleaned = cleaned.strip("_")
    if not cleaned:
        return ""
    head_re = (
        re.compile(rf"^{re.escape(prefix)}\d+$")
        if prefix
        else re.compile(r"^\d+$")
    )
    for path in sorted(PHOTOS_DIR.iterdir()):
        if not path.is_file():
            continue
        stem = path.stem
        if not (stem.endswith(f"_{cleaned}") or f"_{cleaned}." in path.name):
            continue
        head = stem.rsplit("_", 1)[0]
        if not head_re.fullmatch(head):
            continue
        return f"assets/photos/{path.name}"
    return ""


def localize_photos(
    girls: list[dict],
    *,
    prefix: str = "",
    referer: str = WEEKLY_URL,
) -> list[dict]:
    """Download remote photos into docs/assets/photos/ and rewrite paths."""
    out: list[dict] = []
    for i, girl in enumerate(girls, start=1):
        g = dict(girl)
        remote = g.get("photo") or ""
        # Already a local relative path from a previous sync — keep only if the
        # filename belongs to this shop prefix (同名キャストの店舗横断再利用を防ぐ).
        if remote and not remote.startswith("http"):
            local_path = ROOT / "docs" / remote
            fname = Path(remote).name
            head = Path(fname).stem.rsplit("_", 1)[0] if "_" in Path(fname).stem else ""
            head_ok = (
                bool(re.fullmatch(rf"{re.escape(prefix)}\d+", head))
                if prefix
                else bool(re.fullmatch(r"\d+", head))
            )
            if local_path.is_file() and head_ok:
                out.append(g)
                continue
            # Wrong-shop path: drop it so we download/reuse under this prefix.
            g["photo"] = ""
            remote = ""
        reused = existing_local_photo_by_name(g.get("name") or "", prefix=prefix)
        if reused:
            g["photo"] = reused
            out.append(g)
            continue
        source_url = remote if remote.startswith("http") else (girl.get("photo") or "")
        if not source_url.startswith("http"):
            source_url = ""
        fname = safe_filename(i, g.get("name") or "cast", source_url, prefix=prefix)
        dest = PHOTOS_DIR / fname
        rel = f"assets/photos/{fname}"
        if source_url.startswith("http") and download_photo(
            source_url, dest, referer=referer
        ):
            g["photo"] = rel
        elif dest.is_file():
            g["photo"] = rel
        else:
            g["photo"] = ""
        out.append(g)
    return out


def fetch_weekly() -> list[dict]:
    html = requests.get(WEEKLY_URL, headers={"User-Agent": UA}, timeout=40).text
    soup = BeautifulSoup(html, "html.parser")
    girls: list[dict] = []
    for block in soup.select(".shop_info_weekly_girlshift"):
        name_el = block.select_one(".shop_info_weekly_girlshift_girlname")
        if not name_el:
            continue
        raw = name_el.get_text(strip=True)
        m = re.match(r"(.+?)\s*\((\d+)\)", raw)
        name = m.group(1).strip() if m else raw
        age = m.group(2) if m else ""
        img = block.select_one("img.shop_info_weekly_girlshift_picture") or block.select_one(
            "img"
        )
        photo = img.get("src") if img else ""
        if photo and photo.startswith("//"):
            photo = "https:" + photo
        table = block.find("table")
        days: list[dict] = []
        if table:
            trs = table.find_all("tr")
            if len(trs) >= 2:
                dcells = trs[0].find_all(["td", "th"])
                tcells = trs[1].find_all(["td", "th"])
                for i, dc in enumerate(dcells):
                    d = dc.get_text(strip=True)
                    t = tcells[i].get_text(" ", strip=True) if i < len(tcells) else ""
                    if re.search(r"\d{1,2}/\d{1,2}", d):
                        days.append({"date": d, "time": t or "—"})
        girls.append({"name": name, "age": age, "photo": photo, "week": days})
    return localize_photos(girls)


def absolute_shop_url(src: str) -> str:
    if not src:
        return ""
    return urljoin("https://www.mybra-dh.com/", src)


def fetch_staff() -> list[dict]:
    """公式スタッフ一覧（在籍）を staff.html から取得する。"""
    html = requests.get(STAFF_URL, headers={"User-Agent": UA}, timeout=40).text
    soup = BeautifulSoup(html, "html.parser")
    staff: list[dict] = []
    for li in soup.select(".staff-set-box li"):
        name_el = li.select_one(".name")
        if not name_el:
            continue
        name = name_el.get_text(strip=True)
        age_raw = li.select_one(".age")
        age = (age_raw.get_text(strip=True) if age_raw else "").lstrip(".")
        size_el = li.select_one(".size")
        size = size_el.get_text(strip=True) if size_el else ""
        sched_el = li.select_one(".schedule")
        schedule_today = sched_el.get_text(strip=True) if sched_el else ""
        a = li.find("a")
        official_href = (a.get("href") if a else "") or ""
        imgs = li.select(".staff-set-img img")
        photo = ""
        for img in imgs:
            src = absolute_shop_url(img.get("src") or "")
            if src:
                photo = src
                break
        staff.append(
            {
                "name": name,
                "age": age,
                "size": size,
                "photo": photo,
                "schedule_today": schedule_today,
                "official_href": official_href,
            }
        )
    return localize_photos(staff, prefix="s", referer=STAFF_URL)


def enrich_staff_from_schedule(staff: list[dict], schedule: list[dict]) -> list[dict]:
    """週間出勤の写真・年齢で在籍を補強し、本日シフトを補完する。"""
    by_name = {g["name"]: g for g in schedule}
    out: list[dict] = []
    for row in staff:
        s = dict(row)
        weekly = by_name.get(s["name"])
        if weekly:
            if weekly.get("photo") and (
                not s.get("photo") or s["photo"].startswith("http")
            ):
                s["photo"] = weekly["photo"]
            if not s.get("age") and weekly.get("age"):
                s["age"] = weekly["age"]
            # Prefer today's time from weekly table when official schedule_today is empty
            if not s.get("schedule_today"):
                md = datetime.now(JST)
                key = f"{md.month}/{md.day}"
                for day in weekly.get("week") or []:
                    m = re.search(r"(\d{1,2})/(\d{1,2})", day.get("date") or "")
                    if not m:
                        continue
                    if f"{int(m.group(1))}/{int(m.group(2))}" == key:
                        t = day.get("time") or ""
                        if t and t != "—":
                            s["schedule_today"] = t
                        break
        out.append(s)
    return out


def parse_optional_int(block: str, label: str) -> int | None:
    m = re.search(rf"{label}:\s*(\d+|\?)", block)
    if not m:
        return None
    raw = m.group(1)
    if raw == "?":
        return None
    return int(raw)


def parse_results() -> list[dict]:
    comments: list[dict] = []
    for path in sorted(ROOT.glob("result_*.txt")):
        text = path.read_text(encoding="utf-8")
        for block in re.split(r"\n={10,}\n", text):
            if "レス番号:" not in block:
                continue
            num = re.search(r"レス番号:\s*(\d+)", block)
            dt = re.search(r"投稿日時:\s*(.+)", block)
            title = re.search(r"スレッドタイトル:\s*(.+)", block)
            url = re.search(r"スレッドURL:\s*(.+)", block)
            body_m = re.search(r"本文:\n([\s\S]*?)(?:\n引用:|\Z)", block)
            quote_m = re.search(r"引用:\n([\s\S]*)", block)
            body = body_m.group(1).strip() if body_m else ""
            quote = quote_m.group(1).strip() if quote_m else ""
            blob = f"{body}\n{quote}"
            matched = [
                canon
                for canon, aliases in ALIASES.items()
                if any(a in blob for a in aliases)
            ]
            good = parse_optional_int(block, "高評価")
            if good is None:
                good = parse_optional_int(block, "Good")
            bad = parse_optional_int(block, "悪評")
            if bad is None:
                bad = parse_optional_int(block, "Bad")
            tid_m = re.search(r"tid=(\d+)", url.group(1) if url else "")
            comments.append(
                {
                    "res": int(num.group(1)) if num else None,
                    "datetime": dt.group(1).strip() if dt else "",
                    "thread_title": title.group(1).strip() if title else "",
                    "thread_url": url.group(1).strip() if url else "",
                    "tid": tid_m.group(1) if tid_m else "",
                    "body": body,
                    "quote": quote,
                    "names": matched,
                    "good": good,
                    "bad": bad,
                    "source_file": path.name,
                }
            )
    # Dual-keyword runs (ミレ + みれ) can record the same res twice.
    by_key: dict[str, dict] = {}
    for c in comments:
        key = f"{c.get('tid') or ''}:{c.get('res')}"
        prev = by_key.get(key)
        if prev is None:
            by_key[key] = c
            continue
        # Prefer the copy that already has Good/Bad or a longer body.
        prev_score = (prev.get("good") is not None) + (prev.get("bad") is not None) + len(
            prev.get("body") or ""
        )
        cur_score = (c.get("good") is not None) + (c.get("bad") is not None) + len(
            c.get("body") or ""
        )
        if cur_score > prev_score:
            by_key[key] = c
    return list(by_key.values())


def heuristic_polarity(text: str) -> dict:
    """粗めの日本語キーワード極性。長い語を先に見て部分一致の二重計上を減らす。"""
    blob = text or ""
    pos_hits: list[str] = []
    neg_hits: list[str] = []
    remaining = blob
    for word in sorted(POS_KEYWORDS, key=len, reverse=True):
        if word in remaining:
            pos_hits.append(word)
            remaining = remaining.replace(word, " " * len(word))
    remaining = blob
    for word in sorted(NEG_KEYWORDS, key=len, reverse=True):
        if word in remaining:
            neg_hits.append(word)
            remaining = remaining.replace(word, " " * len(word))
    polarity = len(pos_hits) - len(neg_hits)
    if polarity > 0:
        label = "pos"
    elif polarity < 0:
        label = "neg"
    else:
        label = "neu"
    return {
        "polarity": polarity,
        "label": label,
        "pos_hits": pos_hits,
        "neg_hits": neg_hits,
    }


def _parse_rating_rows(rows: object) -> dict[tuple[str, int], tuple[int, int]]:
    out: dict[tuple[str, int], tuple[int, int]] = {}
    if not isinstance(rows, list):
        return out
    for row in rows:
        try:
            tid = str(row.get("tid") or "")
            rrid = int(row.get("rrid"))
            good = int(row.get("1", {}).get("count") or 0)
            bad = int(row.get("2", {}).get("count") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        out[(tid, rrid)] = (good, bad)
    return out


def fetch_ratings_via_chrome(
    pairs: list[tuple[str, int]],
) -> dict[tuple[str, int], tuple[int, int]]:
    """requests が CF で 403 のとき、収集と同じ Chrome 経由で /rating_list/ を取る。"""
    out: dict[tuple[str, int], tuple[int, int]] = {}
    if not pairs:
        return out
    try:
        import collect as bakusai_collect
    except Exception as exc:  # noqa: BLE001
        print(f"chrome rating import failed: {exc}")
        return out
    try:
        chrome = bakusai_collect.find_chrome(None)
    except SystemExit as exc:
        print(f"chrome not found for ratings: {exc}")
        return out
    chunk = 40
    try:
        with bakusai_collect.Browser(chrome) as browser:
            browser.get_html(
                "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/tid=13622254/p=1/"
            )
            for start in range(0, len(pairs), chunk):
                batch = pairs[start : start + chunk]
                expr = f"""
                (async () => {{
                  const pairs = {json.dumps(batch)};
                  const form = new URLSearchParams();
                  pairs.forEach((p, i) => {{
                    form.append('list['+i+'][tid]', p[0]);
                    form.append('list['+i+'][rrid]', String(p[1]));
                  }});
                  const r = await fetch('/rating_list/', {{
                    method: 'POST',
                    headers: {{
                      'X-Requested-With': 'XMLHttpRequest',
                      'Content-Type': 'application/x-www-form-urlencoded'
                    }},
                    body: form.toString(),
                    credentials: 'same-origin'
                  }});
                  const t = await r.text();
                  return JSON.stringify({{status: r.status, body: t}});
                }})()
                """
                try:
                    result = browser._call(
                        "Runtime.evaluate",
                        {
                            "expression": expr,
                            "awaitPromise": True,
                            "returnByValue": True,
                        },
                        timeout=60,
                    )
                    if result.get("exceptionDetails"):
                        raise RuntimeError(str(result["exceptionDetails"])[:300])
                    payload = json.loads(result.get("result", {}).get("value") or "{}")
                    if int(payload.get("status") or 0) != 200:
                        raise RuntimeError(f"status={payload.get('status')}")
                    out.update(_parse_rating_rows(json.loads(payload.get("body") or "[]")))
                except Exception as exc:  # noqa: BLE001
                    print(f"chrome rating_list failed batch@{start}: {exc}")
    except Exception as exc:  # noqa: BLE001
        print(f"chrome rating session failed: {exc}")
    return out


def fetch_ratings(
    pairs: list[tuple[str, int]],
    session: requests.Session | None = None,
) -> dict[tuple[str, int], tuple[int, int]]:
    """POST /rating_list/ で Good(1)/Bad(2) を取る。未ログインでも数値が返る。"""
    out: dict[tuple[str, int], tuple[int, int]] = {}
    if not pairs:
        return out
    sess = session or requests.Session()
    sess.headers.setdefault("User-Agent", UA)
    # Cloudflare 対策: 先に一覧を踏んで cookie を取ってから rating_list を叩く
    try:
        warm = sess.get(
            "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/tid=13622254/p=1/",
            timeout=40,
        )
        referer = warm.url
    except Exception as exc:  # noqa: BLE001
        print(f"rating_list warm-up failed: {exc}")
        referer = "https://bakusai.com/"
    chunk = 40
    for start in range(0, len(pairs), chunk):
        batch = pairs[start : start + chunk]
        form: list[tuple[str, str]] = []
        for i, (tid, rrid) in enumerate(batch):
            form.append((f"list[{i}][tid]", str(tid)))
            form.append((f"list[{i}][rrid]", str(rrid)))
        try:
            resp = sess.post(
                RATING_LIST_URL,
                data=form,
                headers={
                    "Origin": "https://bakusai.com",
                    "Referer": referer,
                    "X-Requested-With": "XMLHttpRequest",
                },
                timeout=40,
            )
            resp.raise_for_status()
            out.update(_parse_rating_rows(resp.json()))
        except Exception as exc:  # noqa: BLE001
            print(f"rating_list failed batch@{start}: {exc}")
            continue
    if len(out) < len(pairs):
        missing = [p for p in pairs if p not in out]
        print(f"rating_list fallback to chrome for {len(missing)} posts")
        out.update(fetch_ratings_via_chrome(missing))
    return out


def enrich_comment_scores(comments: list[dict]) -> list[dict]:
    """高評価/悪評を API で補完し、無ければ本文キーワード極性で score を付ける。"""
    need: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()
    for c in comments:
        tid = c.get("tid") or ""
        res = c.get("res")
        if not tid or res is None:
            continue
        if c.get("good") is not None and c.get("bad") is not None:
            continue
        key = (tid, int(res))
        if key not in seen:
            seen.add(key)
            need.append(key)
    ratings = fetch_ratings(need) if need else {}
    print(f"rating_list requested={len(need)} got={len(ratings)}")

    out: list[dict] = []
    for c in comments:
        row = dict(c)
        tid = row.get("tid") or ""
        res = row.get("res")
        if (
            (row.get("good") is None or row.get("bad") is None)
            and tid
            and res is not None
            and (tid, int(res)) in ratings
        ):
            g, b = ratings[(tid, int(res))]
            row["good"] = g
            row["bad"] = b
            row["rating_source"] = "rating_list"
        elif row.get("good") is not None and row.get("bad") is not None:
            row.setdefault("rating_source", "result_file")

        body_only = row.get("body") or ""
        heur = heuristic_polarity(body_only)
        row["heuristic"] = heur

        good = row.get("good")
        bad = row.get("bad")
        if isinstance(good, int) and isinstance(bad, int) and (good > 0 or bad > 0):
            row["score"] = good - bad
            row["score_method"] = "votes"
            row["pos"] = 1 if (good - bad) > 0 else 0
            row["neg"] = 1 if (good - bad) < 0 else 0
            if good - bad == 0:
                row["pos"] = 0
                row["neg"] = 0
        else:
            pol = int(heur["polarity"])
            row["score"] = pol
            row["score_method"] = "heuristic"
            row["pos"] = 1 if pol > 0 else 0
            row["neg"] = 1 if pol < 0 else 0
        out.append(row)
    return out


def build_ranking(
    comments: list[dict],
    staff: list[dict],
    schedule: list[dict],
) -> list[dict]:
    """キャスト別にコメント件数・高評価・悪評・ネットスコアを集計する。"""
    photo_by_name = {}
    age_by_name = {}
    for src in (staff, schedule):
        for g in src:
            name = g.get("name") or ""
            if not name:
                continue
            if g.get("photo") and name not in photo_by_name:
                photo_by_name[name] = g["photo"]
            if g.get("age") and name not in age_by_name:
                age_by_name[name] = g["age"]

    buckets: dict[str, dict] = {}
    for canon in ALIASES:
        buckets[canon] = {
            "name": canon,
            "comment_count": 0,
            "pos": 0,
            "neg": 0,
            "neu": 0,
            "net_score": 0,
            "good_votes": 0,
            "bad_votes": 0,
            "vote_scored": 0,
            "heuristic_scored": 0,
            "photo": photo_by_name.get(canon, ""),
            "age": age_by_name.get(canon, ""),
        }

    for c in comments:
        names = list(c.get("names") or [])
        if not names:
            continue
        for name in names:
            if name not in buckets:
                buckets[name] = {
                    "name": name,
                    "comment_count": 0,
                    "pos": 0,
                    "neg": 0,
                    "neu": 0,
                    "net_score": 0,
                    "good_votes": 0,
                    "bad_votes": 0,
                    "vote_scored": 0,
                    "heuristic_scored": 0,
                    "photo": photo_by_name.get(name, ""),
                    "age": age_by_name.get(name, ""),
                }
            b = buckets[name]
            b["comment_count"] += 1
            b["net_score"] += int(c.get("score") or 0)
            b["pos"] += int(c.get("pos") or 0)
            b["neg"] += int(c.get("neg") or 0)
            if not c.get("pos") and not c.get("neg"):
                b["neu"] += 1
            if isinstance(c.get("good"), int):
                b["good_votes"] += c["good"]
            if isinstance(c.get("bad"), int):
                b["bad_votes"] += c["bad"]
            if c.get("score_method") == "votes":
                b["vote_scored"] += 1
            else:
                b["heuristic_scored"] += 1

    ranking = [b for b in buckets.values() if b["comment_count"] > 0]
    ranking.sort(
        key=lambda r: (
            r["net_score"],
            r["pos"],
            -r["neg"],
            r["comment_count"],
            r["name"],
        ),
        reverse=True,
    )
    for i, row in enumerate(ranking, start=1):
        row["rank"] = i
    return ranking


def main() -> None:
    girls = fetch_weekly()
    staff = enrich_staff_from_schedule(fetch_staff(), girls)
    comments = enrich_comment_scores(parse_results())
    ranking = build_ranking(comments, staff, girls)
    now = datetime.now(JST)
    payload = {
        "shop": {
            "name": "私のブラジャーどこいった？",
            "area": "日暮里",
            "official": "https://www.mybra-dh.com/top.html",
            "staff": STAFF_URL,
            "weekly": WEEKLY_URL,
            "bakusai": (
                "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/"
                "tid=13622254/ttgid=208/p=1/"
            ),
        },
        "updated_at": now.strftime("%Y-%m-%d %H:%M JST"),
        "note": (
            "出勤は公開週間表の抜粋。在籍は公式スタッフ一覧。"
            "写真は公開サムネをリポジトリに同梱。"
            "爆サイは公開レスのキーワード一致のみ。"
            "ランキングは高評価−悪評（/rating_list/）があればそれを、"
            "無ければ本文の粗めキーワード極性で集計。"
        ),
        "aliases": ALIASES,
        "ranking_method": {
            "votes": "score = good - bad（POST /rating_list/。HTML の ? は未ログイン表示で、API は数値が返る）",
            "heuristic": "本文に対する日本語キーワード極性（よかった/神/また行きたい 対 最悪/ダメ/地雷 など）",
            "prefer": "good または bad が 1 以上なら votes、それ以外は heuristic",
        },
        "schedule": girls,
        "staff": staff,
        "comments": comments,
        "ranking": ranking,
    }
    WEB_DATA.parent.mkdir(parents=True, exist_ok=True)
    WEB_DATA.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"wrote {WEB_DATA} girls={len(girls)} staff={len(staff)} "
        f"comments={len(comments)} ranking={len(ranking)}"
    )


if __name__ == "__main__":
    main()
