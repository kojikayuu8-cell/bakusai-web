#!/usr/bin/env python3
"""週間出勤（風俗情報）と result_*.txt から web/data/app.json を作る。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
WEB_DATA = ROOT / "web" / "data" / "app.json"
WEEKLY_URL = "https://fujoho.jp/index.php?p=shop_info_weekly&id=62918&h=ON"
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
    return girls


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
            if not matched:
                for g in re.findall(r"[ぁ-んァ-ン一-龥A-Za-z]{1,12}", blob):
                    pass
            comments.append(
                {
                    "res": int(num.group(1)) if num else None,
                    "datetime": dt.group(1).strip() if dt else "",
                    "thread_title": title.group(1).strip() if title else "",
                    "thread_url": url.group(1).strip() if url else "",
                    "body": body,
                    "quote": quote,
                    "names": matched,
                    "source_file": path.name,
                }
            )
    return comments


def main() -> None:
    girls = fetch_weekly()
    comments = parse_results()
    now = datetime.now(JST)
    payload = {
        "shop": {
            "name": "私のブラジャーどこいった？",
            "area": "日暮里",
            "official": "https://www.mybra-dh.com/top.html",
            "staff": "https://www.mybra-dh.com/staff.html",
            "weekly": WEEKLY_URL,
            "bakusai": (
                "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/"
                "tid=13622254/ttgid=208/p=1/"
            ),
        },
        "updated_at": now.strftime("%Y-%m-%d %H:%M JST"),
        "note": (
            "出勤は公開週間表の抜粋。写真は掲載せず、公式へ誘導します。"
            "爆サイは公開レスのキーワード一致のみ。"
        ),
        "aliases": ALIASES,
        "schedule": girls,
        "comments": comments,
    }
    WEB_DATA.parent.mkdir(parents=True, exist_ok=True)
    WEB_DATA.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {WEB_DATA} girls={len(girls)} comments={len(comments)}")


if __name__ == "__main__":
    main()
