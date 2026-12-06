#!/usr/bin/env python3
"""サロノワから Noblesse R の在籍・出勤を data/noblesse/ に書き出す。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "noblesse"
PHOTOS = ROOT / "docs" / "assets" / "photos"
BASE = "https://www.salonowa.jp/shop/noblesse-r-7409"
SHOP = "Noblesse R～ノブレスアール～"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/120.0.0.0 Safari/537.36"}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get(url: str) -> str:
    r = requests.get(url, headers=UA, timeout=40)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    return r.text


def kana_variants(name: str) -> list[str]:
    hira = "ぁあぃいぅうぇえぉおかがきぎくぐけげこごさざしじすずせぜそぞただちぢっつづてでとどなにぬねのはばぱひびぴふぶぷへべぺほぼぽまみむめもゃやゅゆょよらりるれろゎわゐゑをんゔー"
    kata = "ァアィイゥウェエォオカガキギクグケゲコゴサザシジスズセゼソゾタダチヂッツヅテデトドナニヌネノハバパヒビピフブプヘベペホボポマミムメモャヤュユョヨラリルレロヮワヰヱヲンヴー"
    to_h = str.maketrans(kata, hira)
    to_k = str.maketrans(hira, kata)
    out = [name]
    for v in (name.translate(to_h), name.translate(to_k)):
        if v and v not in out:
            out.append(v)
    m = re.search(r"([\u3041-\u3096]{2,})$", name)
    if m:
        given = m.group(1)
        for v in (given, given.translate(to_k)):
            if v and v not in out:
                out.append(v)
    return out


def clean_name(raw: str) -> str:
    text = re.sub(r"\s+", " ", (raw or "").strip())
    text = re.sub(r"[（(]\d+[）)]", "", text)
    text = re.sub(r"\d+\s*歳", "", text)
    text = re.sub(r"\s+\d+\s*$", "", text)
    return text.strip()


def bg_url(style: str) -> str:
    m = re.search(r"url\(['\"]?(.*?)['\"]?\)", style or "")
    return m.group(1) if m else ""


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    PHOTOS.mkdir(parents=True, exist_ok=True)

    # drop broken partial downloads with age in filename
    for p in PHOTOS.glob("ns*_*.webp"):
        if re.search(r"\d+歳", p.name) or " " in p.name:
            p.unlink(missing_ok=True)

    by_name: dict[str, dict] = {}

    therapists_html = get(BASE + "/therapists")
    for m in re.finditer(
        r'<script type="application/ld\+json">(.*?)</script>', therapists_html, re.S
    ):
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        nodes = data.get("@graph") if isinstance(data, dict) else data
        if isinstance(data, dict) and not nodes:
            nodes = [data]
        if not isinstance(nodes, list):
            nodes = [nodes]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            if node.get("@type") == "ItemList":
                for el in node.get("itemListElement") or []:
                    item = el.get("item") if isinstance(el, dict) else None
                    if isinstance(item, dict) and item.get("name"):
                        name = clean_name(item["name"])
                        by_name[name] = {
                            "name": name,
                            "url": item.get("url") or "",
                            "image": item.get("image") or "",
                            "girl_id": (
                                re.search(r"/therapist/(\d+)", item.get("url") or "") or [None, ""]
                            )[1],
                        }

    soup = BeautifulSoup(therapists_html, "html.parser")
    for a in soup.select('a[href*="/therapist/"]'):
        href = a.get("href") or ""
        gid_m = re.search(r"/therapist/(\d+)", href)
        if not gid_m:
            continue
        gid = gid_m.group(1)
        label = a.get("aria-label") or ""
        name = ""
        nm = re.match(r"(.+?)を", label)
        if nm:
            name = clean_name(nm.group(1))
        if not name:
            name_el = a.select_one(
                ".p-therapist-card__name, .c-therapist-card__name, .p-shop__today-name, h2, h3"
            )
            if name_el:
                em = name_el.select_one("em")
                raw = name_el.get_text(" ", strip=True)
                if em:
                    raw = raw.replace(em.get_text(), "")
                name = clean_name(raw)
        if not name:
            continue
        age = None
        em = a.select_one("em")
        if em and em.get_text(strip=True).isdigit():
            age = int(em.get_text(strip=True))
        img = ""
        photo = a.select_one("[style*='background-image'], img")
        if photo is not None:
            if photo.name == "img":
                img = photo.get("src") or ""
            else:
                img = bg_url(photo.get("style") or "")
        entry = by_name.get(name) or {"name": name}
        entry["name"] = name
        entry["girl_id"] = gid
        entry["url"] = urljoin(BASE + "/", href)
        if age is not None:
            entry["age"] = age
        if img:
            entry["image"] = img
        by_name[name] = entry

    top = BeautifulSoup(get(BASE), "html.parser")
    today_girls: list[dict] = []
    for a in top.select(".p-shop__today-item"):
        name_el = a.select_one(".p-shop__today-name")
        if not name_el:
            continue
        em = name_el.select_one("em")
        age = int(em.get_text()) if em and em.get_text(strip=True).isdigit() else None
        name = clean_name(name_el.get_text(" ", strip=True).replace(em.get_text() if em else "", ""))
        working = ""
        status = ""
        te = a.select_one(".p-shop__today-time")
        re_ = a.select_one(".p-shop__today-room")
        if te:
            working = te.get_text(strip=True).replace("〜", "～")
        if re_:
            status = re_.get_text(strip=True)
        href = a.get("href") or ""
        gid_m = re.search(r"/therapist/(\d+)", href)
        img = bg_url((a.select_one(".p-shop__today-photo") or {}).get("style") if a.select_one(".p-shop__today-photo") else "")
        ph = a.select_one(".p-shop__today-photo")
        if ph:
            img = bg_url(ph.get("style") or "")
        row = {
            "name": name,
            "age": age,
            "working": working,
            "status": status,
            "girl_id": gid_m.group(1) if gid_m else "",
            "photo_url": img,
            "girl_url": urljoin(BASE + "/", href),
        }
        today_girls.append(row)
        e = by_name.get(name) or {"name": name}
        e["name"] = name
        if age is not None:
            e["age"] = age
        if img:
            e["image"] = img
        if gid_m:
            e["girl_id"] = gid_m.group(1)
            e["url"] = urljoin(BASE + "/", href)
        by_name[name] = e

    girls: list[dict] = []
    for i, name in enumerate(sorted(by_name.keys()), start=1):
        p = by_name[name]
        photo_url = p.get("image") or ""
        local = ""
        if photo_url:
            ext = ".webp" if ".webp" in photo_url else ".jpg"
            dest = PHOTOS / f"ns{i:02d}_{name}{ext}"
            try:
                r = requests.get(photo_url, headers=UA, timeout=40)
                if r.ok and r.content:
                    dest.write_bytes(r.content)
                    local = f"assets/photos/{dest.name}"
                    print(f"photo {dest.name} ({len(r.content)} bytes)")
            except Exception as exc:  # noqa: BLE001
                print(f"photo fail {name}: {exc}")
        today = next((t for t in today_girls if t["name"] == name), None)
        girls.append(
            {
                "name": name,
                "age": p.get("age"),
                "name_raw": f"{name}（{p['age']}）" if p.get("age") else name,
                "photo_url": photo_url,
                "local_photo": local,
                "girl_id": str(p.get("girl_id") or ""),
                "girl_url": p.get("url") or "",
                "copy": "",
                "size": p.get("size") or "",
                "labels": ["本日出勤"] if today else [],
                "today": bool(today),
                "working": (today or {}).get("working") or "",
                "status": (today or {}).get("status") or "",
                "keywords": kana_variants(name),
                "comment_count": 0,
                "comments": [],
            }
        )

    roster = {
        "shop_id": "noblesse",
        "source_url": BASE + "/therapists",
        "shop": SHOP,
        "fetched_at": utc_now(),
        "since_year": 2024,
        "listed_count": len(girls),
        "count": len(girls),
        "girls_with_comments": 0,
        "total_comment_hits": 0,
        "girls": girls,
    }
    (OUT / "roster.json").write_text(json.dumps(roster, ensure_ascii=False), encoding="utf-8")

    att_girls = []
    for t in today_girls:
        kws = next((g["keywords"] for g in girls if g["name"] == t["name"]), [t["name"]])
        att_girls.append(
            {
                "name": t["name"],
                "photo_url": t.get("photo_url") or "",
                "girl_url": t.get("girl_url") or "",
                "girl_id": t.get("girl_id") or "",
                "age": t.get("age"),
                "copy": "",
                "working": t.get("working") or "",
                "status": t.get("status") or "",
                "keywords": kws,
                "comment_count": 0,
                "comments": [],
            }
        )
    attendance = {
        "shop_id": "noblesse",
        "source_url": BASE,
        "shop": SHOP,
        "fetched_at": utc_now(),
        "date_label": "",
        "since_year": 2024,
        "count": len(att_girls),
        "girls_with_comments": 0,
        "total_comment_hits": 0,
        "girls": att_girls,
    }
    (OUT / "attendance.json").write_text(
        json.dumps(attendance, ensure_ascii=False), encoding="utf-8"
    )

    week = {
        "shop_id": "noblesse",
        "source_url": BASE + "/schedule",
        "shop": SHOP,
        "fetched_at": utc_now(),
        "since_year": 2024,
        "day_labels": [],
        "count_unique": len(att_girls),
        "girls_with_comments": 0,
        "total_comment_hits": 0,
        "days": [],
        "girls": [
            {
                "name": g["name"],
                "photo_url": g.get("photo_url") or "",
                "girl_url": g.get("girl_url") or "",
                "girl_id": g.get("girl_id") or "",
                "age": g.get("age"),
                "copy": "",
                "working": g.get("working") or "",
                "status": g.get("status") or "",
                "keywords": next(
                    (x["keywords"] for x in girls if x["name"] == g["name"]), [g["name"]]
                ),
                "comment_count": 0,
                "comments": [],
            }
            for g in att_girls
        ],
    }
    (OUT / "week.json").write_text(json.dumps(week, ensure_ascii=False), encoding="utf-8")
    print(f"roster={len(girls)} attendance={len(att_girls)}")
    print("today:", [g["name"] for g in att_girls])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
