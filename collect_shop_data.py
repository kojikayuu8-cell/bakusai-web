#!/usr/bin/env python3
"""店舗1件分: fujoho 出勤/在籍 + 爆サイ全レス → data/{shop_id}/

使い方:
  python3 collect_shop_data.py --shop ayame
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

import collect as bakusai

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
UA = bakusai.UA
JST_NOTE = timezone.utc

SHOPS = {
    "ayame": {
        "id": "ayame",
        "fujoho_id": "69566",
        "name": "菖蒲（あやめ）",
        "short_name": "あやめ",
        "area": "日暮里",
        "source_url": "https://fujoho.jp/index.php?p=shop_info&id=69566",
        "bakusai_start_url": (
            "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=5869/tid=13579128/p=1/"
        ),
        "cache_dir": "mire_work/cache_ayame",
        "data_dir": "ayame",
        "search_placeholders": ["キヨシ", "さくらば", "ここみ"],
        "official": "http://ayame.click/",
    },
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def fetch_html(url: str) -> str:
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=40)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return resp.text


def kana_variants(name: str) -> list[str]:
    """名前から簡易ひらがな/カタカナ別名を作る。"""
    hira = "ぁあぃいぅうぇえぉおかがきぎくぐけげこごさざしじすずせぜそぞただちぢっつづてでとどなにぬねのはばぱひびぴふぶぷへべぺほぼぽまみむめもゃやゅゆょよらりるれろゎわゐゑをんゔー"
    kata = "ァアィイゥウェエォオカガキギクグケゲコゴサザシジスズセゼソゾタダチヂッツヅテデトドナニヌネノハバパヒビピフブプヘベペホボポマミムメモャヤュユョヨラリルレロヮワヰヱヲンヴー"
    to_h = str.maketrans(kata, hira)
    to_k = str.maketrans(hira, kata)
    out = [name]
    h = name.translate(to_h)
    k = name.translate(to_k)
    for v in (h, k):
        if v and v not in out:
            out.append(v)
    return out


def parse_name_age(raw: str) -> tuple[str, str | int | None]:
    text = (raw or "").strip()
    m = re.match(r"(.+?)\s*[\(（]\s*(\d+)\s*[\)）]\s*$", text)
    if m:
        return m.group(1).strip(), int(m.group(2))
    return text, None


def abs_url(src: str) -> str:
    if not src:
        return ""
    if src.startswith("//"):
        return "https:" + src
    return urljoin("https://fujoho.jp/", src)


def girl_id_from_href(href: str) -> str:
    m = re.search(r"[?&]id=(\d+)", href or "")
    return m.group(1) if m else ""


def scrape_roster(fujoho_id: str, shop_id: str, shop_name: str) -> dict:
    url = f"https://fujoho.jp/index.php?p=shop_girl_list&id={fujoho_id}"
    soup = BeautifulSoup(fetch_html(url), "html.parser")
    girls: list[dict] = []
    for li in soup.select("li.main_section_list_item"):
        a = li.select_one("a.main_section_list_inner[href]")
        if not a:
            continue
        name_el = li.select_one(".main_section_list_name")
        name, age = parse_name_age(name_el.get_text(strip=True) if name_el else "")
        if not name:
            continue
        img = li.select_one("img.main_section_list_img_object")
        photo = ""
        if img:
            photo = abs_url(img.get("data-original") or img.get("src") or "")
        size_el = li.select_one(".main_section_list_size")
        copy_el = li.select_one(".main_section_list_copy")
        labels = [
            el.get_text(strip=True)
            for el in li.select(".main_section_list_img_label_common")
            if el.get_text(strip=True)
        ]
        href = a.get("href") or ""
        gid = girl_id_from_href(href)
        girls.append(
            {
                "name": name,
                "age": age,
                "name_raw": name_el.get_text(strip=True) if name_el else name,
                "photo_url": photo,
                "girl_id": gid,
                "girl_url": abs_url(href),
                "copy": copy_el.get_text(strip=True) if copy_el else "",
                "size": size_el.get_text(strip=True) if size_el else "",
                "labels": labels,
                "today": any("本日出勤" in x for x in labels),
                "working": "",
                "status": "",
                "keywords": kana_variants(name),
                "comment_count": 0,
                "comments": [],
            }
        )
    return {
        "shop_id": shop_id,
        "source_url": url,
        "shop": shop_name,
        "fetched_at": utc_now(),
        "since_year": 2024,
        "listed_count": len(girls),
        "count": len(girls),
        "girls_with_comments": 0,
        "total_comment_hits": 0,
        "girls": girls,
    }


def scrape_weekly(fujoho_id: str, shop_id: str, shop_name: str) -> dict:
    url = f"https://fujoho.jp/index.php?p=shop_info_weekly&id={fujoho_id}&h=ON"
    soup = BeautifulSoup(fetch_html(url), "html.parser")
    day_labels: list[str] = []
    girls: list[dict] = []
    for block in soup.select(".shop_info_weekly_girlshift"):
        name_el = block.select_one(".shop_info_weekly_girlshift_girlname")
        name, age = parse_name_age(name_el.get_text(strip=True) if name_el else "")
        if not name:
            continue
        img = block.select_one("img.shop_info_weekly_girlshift_picture")
        photo = abs_url(img.get("src") or "") if img else ""
        a = block.select_one("a.shop_info_weekly_girlshift_link[href]")
        href = a.get("href") if a else ""
        gid = girl_id_from_href(href or "")
        keys = block.select(".shop_info_weekly_girlshift_key")
        vals = block.select(".shop_info_weekly_girlshift_data")
        schedule = []
        for i, key in enumerate(keys):
            label = key.get_text(strip=True)
            if not day_labels or (i < len(day_labels) and day_labels[i] != label):
                if i >= len(day_labels):
                    day_labels.append(label)
            cell = vals[i] if i < len(vals) else None
            working = ""
            status = ""
            if cell:
                time_el = cell.select_one(".shop_info_weekly_girlshift_time")
                if time_el:
                    working = re.sub(r"\s+", "", time_el.get_text("～", strip=True))
                    working = working.replace("~~", "～").replace("~", "～")
                st = cell.select_one(".shop_info_weekly_girlshift_status")
                if st:
                    status = st.get_text(strip=True)
                if not working:
                    raw = cell.get_text(" ", strip=True)
                    if raw in {"休", "休み", "-", "―", "—"}:
                        working = ""
            schedule.append(
                {
                    "date_label": label,
                    "day_index": i,
                    "working": working,
                    "status": status,
                }
            )
        girls.append(
            {
                "name": name,
                "photo_url": photo,
                "girl_url": abs_url(href) if href else "",
                "girl_id": gid,
                "age": age,
                "copy": "",
                "working": "",
                "status": "",
                "keywords": kana_variants(name),
                "comment_count": 0,
                "comments": [],
                "schedule": schedule,
            }
        )
    return {
        "shop_id": shop_id,
        "source_url": url.rstrip("&h=ON").replace("&h=ON", ""),
        "shop": shop_name,
        "fetched_at": utc_now(),
        "since_year": 2024,
        "day_labels": day_labels,
        "count_unique": len(girls),
        "girls_with_comments": 0,
        "total_comment_hits": 0,
        "days": [],
        "girls": girls,
    }


def scrape_attendance(fujoho_id: str, shop_id: str, shop_name: str) -> dict:
    url = f"https://fujoho.jp/index.php?p=shop_info&id={fujoho_id}"
    soup = BeautifulSoup(fetch_html(url), "html.parser")
    girls: list[dict] = []
    # 出勤表: main_section_info_item / 在籍流用: main_section_list_item
    items = soup.select("li.main_section_info_item") or soup.select("li.main_section_list_item")
    for li in items:
        a = li.select_one("a[href*='p=girl']")
        if not a:
            continue
        name_el = li.select_one(
            ".main_section_info_name, .main_section_list_name, .main_section_info_girlname"
        )
        raw_name = ""
        if name_el:
            raw_name = name_el.get_text(strip=True)
        else:
            # fallback: img alt "キヨシ 菖蒲…" or link text
            img0 = li.select_one("img[alt]")
            if img0 and img0.get("alt"):
                raw_name = img0["alt"].split()[0]
            else:
                m = re.search(r"([^\s\(（]+)\s*[（(]\d+[）)]", a.get_text(" ", strip=True))
                raw_name = m.group(0) if m else ""
        name, age = parse_name_age(raw_name)
        if not name:
            # try from full link text: …ももか（20）…
            m = re.search(r"([^\s]+)\s*[（(](\d+)[）)]", a.get_text(" ", strip=True))
            if m:
                name, age = m.group(1), int(m.group(2))
        if not name:
            continue
        img = li.select_one("img.main_section_info_img_object, img.main_section_list_img_object, img[src*='img_girl']")
        photo = abs_url(img.get("data-original") or img.get("src") or "") if img else ""
        href = a.get("href") or ""
        tags = [
            t.get_text(strip=True)
            for t in li.select(
                ".main_section_info_tag_object, .main_section_list_tag_object, .main_section_info_time"
            )
        ]
        blob = a.get_text(" ", strip=True)
        working = next((t for t in tags if "～" in t or "~" in t or re.search(r"\d+:\d+", t)), "")
        if not working:
            m = re.search(r"(\d{1,2}:\d{2}\s*[～~].*?)(?:\s|$)", blob)
            working = m.group(1).strip() if m else ""
        status = ""
        for t in tags + [blob]:
            if any(x in t for x in ("待機", "満員", "受付", "すぐヒメ")):
                # pick short status fragment
                for x in ("満員御礼", "待機中", "受付終了", "すぐヒメ"):
                    if x in t:
                        status = x
                        break
                if status:
                    break
        copy_el = li.select_one(".main_section_info_copy, .main_section_list_copy")
        girls.append(
            {
                "name": name,
                "photo_url": photo,
                "girl_url": abs_url(href),
                "girl_id": girl_id_from_href(href),
                "age": age,
                "copy": copy_el.get_text(strip=True) if copy_el else "",
                "working": working,
                "status": status,
                "keywords": kana_variants(name),
                "comment_count": 0,
                "comments": [],
            }
        )
    # date label from title if any
    title = soup.select_one("h1.shop_contents_main_title")
    date_label = ""
    if title:
        m = re.search(r"(\d{1,2}/\d{1,2}\([^)]+\))", title.get_text(" ", strip=True))
        if m:
            date_label = m.group(1)
    return {
        "shop_id": shop_id,
        "source_url": url,
        "shop": shop_name,
        "fetched_at": utc_now(),
        "date_label": date_label,
        "since_year": 2024,
        "count": len(girls),
        "girls_with_comments": 0,
        "total_comment_hits": 0,
        "girls": girls,
    }


def crawl_all_posts(
    start_url: str,
    *,
    delay: float,
    since_year: int,
    max_threads: int | None,
) -> dict:
    chrome = bakusai.find_chrome(None)
    start = bakusai.parse_thread_url(start_url)
    since = datetime(since_year, 1, 1).date()
    threads_meta: list[dict] = []
    all_posts: list[dict] = []
    seen: set[tuple[str, int]] = set()

    with bakusai.Browser(chrome) as browser:
        client = bakusai.Client(delay, browser)
        current = start
        thread_i = 0
        while current:
            thread_i += 1
            if max_threads is not None and thread_i > max_threads:
                bakusai.log(f"max-threads={max_threads} で停止")
                break
            try:
                page = client.fetch_list(current, 1)
            except Exception as exc:  # noqa: BLE001
                bakusai.log(f"スレ取得失敗 tid={current.tid}: {exc}")
                break
            title = page.title or current.tid
            bakusai.log(f"スレ開始 {title} tid={current.tid} max_page={page.max_page}")
            stop_older = False
            thread_posts = 0
            for pno in range(1, page.max_page + 1):
                try:
                    meta = page if pno == 1 else client.fetch_list(current, pno)
                except bakusai.EndOfPages as exc:
                    bakusai.log(str(exc))
                    break
                except bakusai.SamePageError as exc:
                    bakusai.log(f"同一ページ検出: {exc} — 個別取得へは落とさず次スレへ")
                    break
                except Exception as exc:  # noqa: BLE001
                    bakusai.log(f"p={pno} 失敗: {exc}")
                    break
                if not meta.posts:
                    continue
                # list pages are newest-first chunks; detect since boundary
                for post in meta.posts:
                    key = (current.tid, post.res)
                    if key in seen:
                        continue
                    seen.add(key)
                    if post.dt and post.dt.date() < since:
                        stop_older = True
                        continue
                    quote = "\n".join(post.quotes) if post.quotes else ""
                    all_posts.append(
                        {
                            "tid": current.tid,
                            "title": title,
                            "num": post.res,
                            "time": post.dt_text
                            or (post.dt.strftime("%Y/%m/%d %H:%M") if post.dt else ""),
                            "name": "匿名さん",
                            "body": post.body,
                            "quote": quote,
                            "acode": current.acode,
                            "ctgid": current.ctgid,
                            "bid": current.bid,
                        }
                    )
                    thread_posts += 1
                bakusai.log(
                    f"取得 tid={current.tid} p={pno}/{page.max_page} "
                    f"page_posts={len(meta.posts)} total={len(all_posts)}"
                )
            threads_meta.append({"tid": current.tid, "title": title, "posts": thread_posts})
            if stop_older:
                bakusai.log("since 境界のためこれより古いスレは取りません")
                break
            if not page.prev_url:
                break
            try:
                current = bakusai.parse_thread_url(page.prev_url)
            except ValueError:
                break

    all_posts.sort(key=lambda p: (p["tid"], p["num"]))
    return {
        "generated_at": utc_now(),
        "shop_id": "",
        "shop": "",
        "source": "collect_shop_data.py",
        "thread_count": len(threads_meta),
        "post_count": len(all_posts),
        "default_url": start_url,
        "threads": threads_meta,
        "posts": all_posts,
    }


def match_into_girls(girls: list[dict], posts: list[dict], *, limit_per_girl: int = 60) -> None:
    for g in girls:
        kws = list(g.get("keywords") or [g["name"]])
        hits = []
        for post in posts:
            blob = f"{post.get('body') or ''}\n{post.get('quote') or ''}"
            matched = next((kw for kw in kws if kw and kw in blob), None)
            if not matched:
                continue
            hits.append(
                {
                    "tid": post["tid"],
                    "title": post.get("title") or "",
                    "num": post["num"],
                    "time": post.get("time") or "",
                    "name": post.get("name") or "匿名さん",
                    "body": post.get("body") or "",
                    "quote": post.get("quote") or "",
                    "matched_keyword": matched,
                    "matched_in": "本文" if matched in (post.get("body") or "") else "引用",
                    "res_url": (
                        f"https://bakusai.com/thr_res_show/acode={post.get('acode','3')}/"
                        f"ctgid={post.get('ctgid','103')}/bid={post.get('bid')}/"
                        f"tid={post['tid']}/rrid={post['num']}/#res{post['num']}"
                    ),
                }
            )
        g["comment_count"] = len(hits)
        # keep newest-ish first (posts sorted ascending; reverse for display)
        g["comments"] = list(reversed(hits))[:limit_per_girl]


def enrich_payload(payload: dict, posts: list[dict]) -> dict:
    girls = payload.get("girls") or []
    match_into_girls(girls, posts)
    payload["girls_with_comments"] = sum(1 for g in girls if g.get("comment_count"))
    payload["total_comment_hits"] = sum(int(g.get("comment_count") or 0) for g in girls)
    return payload


def update_shops_json(shop_cfg: dict) -> None:
    path = DATA / "shops.json"
    shops = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    slim = {
        "id": shop_cfg["id"],
        "fujoho_id": shop_cfg["fujoho_id"],
        "name": shop_cfg["name"],
        "short_name": shop_cfg["short_name"],
        "area": shop_cfg["area"],
        "source_url": shop_cfg["source_url"],
        "bakusai_start_url": shop_cfg["bakusai_start_url"],
        "cache_dir": shop_cfg["cache_dir"],
        "data_dir": shop_cfg["data_dir"],
        "search_placeholders": shop_cfg["search_placeholders"],
    }
    by_id = {s["id"]: i for i, s in enumerate(shops)}
    if shop_cfg["id"] in by_id:
        shops[by_id[shop_cfg["id"]]] = slim
    else:
        shops.append(slim)
    path.write_text(json.dumps(shops, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shop", default="ayame", choices=sorted(SHOPS.keys()))
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument("--since-year", type=int, default=2024)
    parser.add_argument("--max-threads", type=int, default=None)
    parser.add_argument("--skip-bakusai", action="store_true")
    parser.add_argument("--skip-fujoho", action="store_true")
    args = parser.parse_args()
    cfg = SHOPS[args.shop]
    out_dir = DATA / cfg["data_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)

    update_shops_json(cfg)

    roster = week = attendance = None
    if not args.skip_fujoho:
        bakusai.log("fujoho roster...")
        roster = scrape_roster(cfg["fujoho_id"], cfg["id"], cfg["name"])
        bakusai.log(f"roster girls={roster['count']}")
        bakusai.log("fujoho weekly...")
        week = scrape_weekly(cfg["fujoho_id"], cfg["id"], cfg["name"])
        bakusai.log(f"weekly girls={week['count_unique']}")
        bakusai.log("fujoho attendance...")
        attendance = scrape_attendance(cfg["fujoho_id"], cfg["id"], cfg["name"])
        bakusai.log(f"attendance girls={attendance['count']}")
    else:
        roster = json.loads((out_dir / "roster.json").read_text(encoding="utf-8"))
        week = json.loads((out_dir / "week.json").read_text(encoding="utf-8"))
        attendance = json.loads((out_dir / "attendance.json").read_text(encoding="utf-8"))

    if args.skip_bakusai and (out_dir / "posts.json").is_file():
        posts_payload = json.loads((out_dir / "posts.json").read_text(encoding="utf-8"))
    else:
        bakusai.log("bakusai crawl all posts...")
        posts_payload = crawl_all_posts(
            cfg["bakusai_start_url"],
            delay=args.delay,
            since_year=args.since_year,
            max_threads=args.max_threads,
        )
        posts_payload["shop_id"] = cfg["id"]
        posts_payload["shop"] = cfg["name"]

    posts = posts_payload.get("posts") or []
    roster = enrich_payload(roster, posts)
    week = enrich_payload(week, posts)
    attendance = enrich_payload(attendance, posts)

    (out_dir / "roster.json").write_text(
        json.dumps(roster, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / "week.json").write_text(json.dumps(week, ensure_ascii=False), encoding="utf-8")
    (out_dir / "attendance.json").write_text(
        json.dumps(attendance, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / "posts.json").write_text(
        json.dumps(posts_payload, ensure_ascii=False), encoding="utf-8"
    )
    bakusai.log(
        f"done {out_dir} posts={len(posts)} roster_hits={roster['total_comment_hits']} "
        f"week_hits={week['total_comment_hits']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
