#!/usr/bin/env python3
"""週間出勤・公式在籍・result_*.txt から web/data/app.json を作る。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
WEB_DATA = ROOT / "web" / "data" / "app.json"
PHOTOS_DIR = ROOT / "web" / "assets" / "photos"
WEEKLY_URL = "https://fujoho.jp/index.php?p=shop_info_weekly&id=62918&h=ON"
STAFF_URL = "https://www.mybra-dh.com/staff.html"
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


def existing_local_photo_by_name(name: str) -> str:
    """Reuse an already-downloaded photo whose filename contains the cast name."""
    if not PHOTOS_DIR.is_dir():
        return ""
    cleaned = re.sub(r"[^\w\u3040-\u30ff\u4e00-\u9fff\-]+", "_", name, flags=re.UNICODE)
    cleaned = cleaned.strip("_")
    if not cleaned:
        return ""
    for path in sorted(PHOTOS_DIR.iterdir()):
        if not path.is_file():
            continue
        stem = path.stem
        # filenames look like 02_みれ or s03_ももえ
        if stem.endswith(f"_{cleaned}") or f"_{cleaned}." in path.name:
            return f"assets/photos/{path.name}"
    return ""


def localize_photos(
    girls: list[dict],
    *,
    prefix: str = "",
    referer: str = WEEKLY_URL,
) -> list[dict]:
    """Download remote photos into web/assets/photos/ and rewrite paths."""
    out: list[dict] = []
    for i, girl in enumerate(girls, start=1):
        g = dict(girl)
        remote = g.get("photo") or ""
        # Already a local relative path from a previous sync
        if remote and not remote.startswith("http"):
            local_path = ROOT / "web" / remote
            if local_path.is_file():
                out.append(g)
                continue
        reused = existing_local_photo_by_name(g.get("name") or "")
        if reused:
            g["photo"] = reused
            out.append(g)
            continue
        fname = safe_filename(i, g.get("name") or "cast", remote, prefix=prefix)
        dest = PHOTOS_DIR / fname
        rel = f"assets/photos/{fname}"
        if remote.startswith("http") and download_photo(remote, dest, referer=referer):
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
    staff = enrich_staff_from_schedule(fetch_staff(), girls)
    comments = parse_results()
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
        ),
        "aliases": ALIASES,
        "schedule": girls,
        "staff": staff,
        "comments": comments,
    }
    WEB_DATA.parent.mkdir(parents=True, exist_ok=True)
    WEB_DATA.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {WEB_DATA} girls={len(girls)} staff={len(staff)} comments={len(comments)}")


if __name__ == "__main__":
    main()
