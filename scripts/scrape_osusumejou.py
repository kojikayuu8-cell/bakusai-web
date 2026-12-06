#!/usr/bin/env python3
"""オススメ嬢（osusumejou.com）の公開口コミリードを収集する。

全文（/feedbacks/detail/*）は会員登録が必要。スタッフ別一覧のリード文
（約40文字＋日時＋ニックネーム）は未ログインで取得できるので、それを保存する。

対象 shop_id → osusumejou shop id:
  pandora 318 / maria 184 / versailles 317 / rothenburg 118
  harburg はサイト未掲載。

使い方:
  python3 scripts/scrape_osusumejou.py
  python3 scripts/scrape_osusumejou.py --shop pandora --shop versailles
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
JST = timezone(timedelta(hours=9))
BASE = "https://osusumejou.com"

# bakusai-web shop_id → osusumejou numeric shop id
SHOP_IDS = {
    "pandora": 318,
    "maria": 184,
    "versailles": 317,
    "rothenburg": 118,
}


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ja,en;q=0.8"})
    return s


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\u3000", " ")).strip()


def parse_nickname_block(raw: str) -> tuple[str, str]:
    """《 nick : 2024/08/28 》 → (nick, datetime)."""
    text = normalize_space(raw)
    text = text.strip("《》").strip()
    m = re.search(r"^(.*?)\s*:\s*(\d{4}/\d{2}/\d{2})\s*$", text)
    if m:
        return m.group(1).strip(), m.group(2)
    m = re.search(r"(\d{4}/\d{2}/\d{2})", text)
    if m:
        nick = text[: m.start()].strip(" :：")
        return nick, m.group(1)
    return text, ""


def clean_snippet(raw: str) -> str:
    text = (raw or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\s*もっと読む\s*$", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text.strip()


def list_girls(sess: requests.Session, oj_shop_id: int) -> list[dict]:
    url = f"{BASE}/feedbacks/{oj_shop_id}"
    r = sess.get(url, timeout=40)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    out: list[dict] = []
    seen: set[str] = set()
    for a in soup.select('a[href*="/feedbacks/staff/"]'):
        label = normalize_space(a.get_text(" ", strip=True))
        m = re.match(r"^(.+?)\((\d+)\)\s*$", label)
        if not m:
            continue
        href = a.get("href") or ""
        staff_id = href.rstrip("/").split("/")[-1]
        if not staff_id.isdigit() or staff_id in seen:
            continue
        seen.add(staff_id)
        out.append(
            {
                "name": normalize_space(m.group(1)),
                "name_compact": re.sub(r"\s+", "", m.group(1)),
                "claimed_count": int(m.group(2)),
                "staff_id": staff_id,
                "staff_url": urljoin(BASE, href),
            }
        )
    return out


def scrape_staff_pages(sess: requests.Session, staff_url: str) -> list[dict]:
    reviews: list[dict] = []
    page = 1
    while True:
        url = staff_url if page == 1 else f"{staff_url}/page:{page}"
        r = sess.get(url, timeout=40)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        page_items = 0
        for nick_el in soup.select("p.nickname"):
            comment_el = nick_el.find_next(
                "p", class_=re.compile(r"fb_comment")
            )
            if comment_el is None:
                continue
            nick, dt = parse_nickname_block(nick_el.get_text(" ", strip=True))
            body = clean_snippet(comment_el.get_text("\n", strip=True))
            more = comment_el.find("a", href=re.compile(r"/feedbacks/detail/"))
            detail_path = more.get("href") if more else None
            detail_id = None
            if detail_path:
                m = re.search(r"/feedbacks/detail/(\d+)", detail_path)
                detail_id = m.group(1) if m else None
            if not body:
                continue
            reviews.append(
                {
                    "nickname": nick,
                    "datetime": dt,
                    "body": body,
                    "truncated": bool(detail_id),
                    "detail_id": detail_id,
                    "detail_url": urljoin(BASE, detail_path) if detail_path else "",
                    "list_url": url,
                }
            )
            page_items += 1
        if page_items == 0:
            break
        next_pages = {
            int(x)
            for x in re.findall(
                rf"{re.escape(staff_url.replace(BASE, ''))}/page:(\d+)",
                r.text,
            )
        }
        # href may be relative without domain
        next_pages |= {
            int(x)
            for x in re.findall(
                rf"/feedbacks/staff/\d+/page:(\d+)",
                r.text,
            )
        }
        if page + 1 not in next_pages:
            break
        page += 1
        time.sleep(0.35)
    return reviews


def scrape_shop(sess: requests.Session, shop_id: str, oj_shop_id: int) -> dict:
    girls = list_girls(sess, oj_shop_id)
    cast_reviews: list[dict] = []
    for g in girls:
        time.sleep(0.35)
        reviews = scrape_staff_pages(sess, g["staff_url"])
        cast_reviews.append(
            {
                **g,
                "review_count": len(reviews),
                "reviews": reviews,
            }
        )
        print(
            f"  {shop_id}: {g['name']} claimed={g['claimed_count']} "
            f"got={len(reviews)}"
        )
    total = sum(c["review_count"] for c in cast_reviews)
    return {
        "shop_id": shop_id,
        "osusumejou_shop_id": oj_shop_id,
        "source": "osusumejou.com",
        "source_url": f"{BASE}/feedbacks/{oj_shop_id}",
        "fetched_at": datetime.now(JST).strftime("%Y-%m-%dT%H:%M:%S%z"),
        "note": (
            "公開リード文のみ。全文は会員登録が必要（/feedbacks/detail/*）。"
        ),
        "girl_count": len(cast_reviews),
        "review_count": total,
        "girls": cast_reviews,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--shop",
        action="append",
        dest="shops",
        choices=sorted(SHOP_IDS.keys()),
        help="shop id (repeatable). default: all mapped shops",
    )
    args = parser.parse_args()
    targets = args.shops or list(SHOP_IDS.keys())

    sess = session()
    for shop_id in targets:
        oj_id = SHOP_IDS[shop_id]
        print(f"scrape {shop_id} (osusumejou {oj_id})")
        payload = scrape_shop(sess, shop_id, oj_id)
        out_dir = ROOT / "data" / shop_id
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / "osusumejou.json"
        out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"wrote {out} girls={payload['girl_count']} reviews={payload['review_count']}")


if __name__ == "__main__":
    main()
