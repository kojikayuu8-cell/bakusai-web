#!/usr/bin/env python3
"""会員ログイン後の在籍一覧から NN/NS マーク（★/☆）を収集する。

対象（会員ページでマーク表示がある店）:
  - パンドラ: ★ = NS/NN（ID 3874 / PASS 6969）
  - ハールブルク: ★ = NS/NN（ID 6802 / PASS 4977）
  - ローテンブルク: ★ = NS/NN（ID 5808 / PASS 0039）

聖女・ヴェルサイユは 2026 時点で会員マーク方式なし（要口コミ確認）。

使い方:
  python3 scripts/scrape_member_nn.py
  python3 scripts/scrape_member_nn.py --shop pandora
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
JST = timezone(timedelta(hours=9))

SHOPS = {
    "pandora": {
        "name": "パンドラ（吉原）",
        "base": "https://www.y-pandora.jp",
        "id_field": "pandora_membersID",
        "pw_field": "pandora_membersPW",
        "submit": "pandora_members",
        "member_id": "3874",
        "member_pw": "6969",
        "mark_meaning": "★ = NS/NN（会員在籍一覧）",
    },
    "harburg": {
        "name": "ハールブルク",
        "base": "https://www.harburg.jp",
        "id_field": "harburg_membersID",
        "pw_field": "harburg_membersPW",
        "submit": "harburg_members",
        "member_id": "6802",
        "member_pw": "4977",
        "mark_meaning": "★ = NS/NN（会員在籍一覧）",
    },
    "rothenburg": {
        "name": "ローテンブルク",
        "base": "https://www.rothen.jp",
        "id_field": "rothen_membersID",
        "pw_field": "rothen_membersPW",
        "submit": "rothen_members",
        "member_id": "5808",
        "member_pw": "0039",
        "mark_meaning": "★ = NS/NN（会員在籍一覧）",
    },
}


def clean_name(raw: str) -> str:
    name = re.sub(r"[★☆]", "", raw or "")
    name = re.sub(r"[（(]\d+[）)]", "", name)
    name = re.sub(r"\b[A-Z][A-Z0-9\-]*\b", "", name).strip()
    parts = name.split()
    if len(parts) >= 2:
        kanji_idx = next(
            (i for i, p in enumerate(parts) if re.search(r"[\u4e00-\u9fff]", p)),
            None,
        )
        if kanji_idx is not None and kanji_idx > 0:
            name = "".join(parts[kanji_idx:])
        else:
            name = "".join(parts)
    return re.sub(r"\s+", "", name)


def scrape_shop(shop_id: str, cfg: dict) -> dict:
    base = cfg["base"]
    session = requests.Session()
    session.headers.update({"User-Agent": UA})
    session.get(f"{base}/pc/", timeout=30)
    session.post(
        f"{base}/member_confirm.php",
        data={
            "login_type": "pc",
            "uri": "/pc/companion.php",
            cfg["id_field"]: cfg["member_id"],
            cfg["pw_field"]: cfg["member_pw"],
            cfg["submit"]: "LOGIN",
        },
        timeout=40,
    )
    resp = session.get(f"{base}/pc/companion.php", timeout=40)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    soup = BeautifulSoup(resp.text, "html.parser")

    girls: list[dict] = []
    seen: set[str] = set()
    anchors = soup.select(
        "#companion_list > li > a[href*='profile.php?id='], "
        "ul#companion_list li a[href*='profile.php?id=']"
    )
    if not anchors:
        anchors = [
            a
            for a in soup.select("a[href*='profile.php?id=']")
            if a.select_one("dt.name")
        ]

    for a in anchors:
        m = re.search(r"id=([^&\"']+)", a.get("href") or "")
        gid = m.group(1) if m else ""
        if not gid or gid in seen:
            continue
        seen.add(gid)
        dt = a.select_one("dt.name") or a.select_one(".name")
        raw = dt.get_text(" ", strip=True) if dt else a.get_text(" ", strip=True)
        star = "★" if "★" in raw else ("☆" if "☆" in raw else "")
        name_display = clean_name(raw)
        size = ""
        size_el = a.select_one("dd.size")
        if size_el:
            t = re.sub(r"\s+", "", size_el.get_text(" ", strip=True))
            sm = re.search(r"T\.?(\d+)B\.?(.+?)W\.?(\d+)H\.?(\d+)", t)
            if sm:
                size = f"T{sm.group(1)} / {sm.group(2)}-{sm.group(3)}-{sm.group(4)}"
        age = None
        am = re.search(r"Age\.?\s*(\d+)", a.get_text(" ", strip=True), re.I)
        if am:
            age = int(am.group(1))
        else:
            am = re.search(r"[（(](\d+)[）)]", raw)
            if am:
                age = int(am.group(1))
        girls.append(
            {
                "id": gid,
                "name": name_display,
                "name_display": name_display,
                "name_raw": raw,
                "member_mark": star,
                "nn": bool(star),
                "nn_label": f"NN{star}" if star else "マークなし",
                "nn_source": "member_page",
                "age": age,
                "size": size,
                "profile_url": f"{base}/pc/profile.php?id={gid}",
                "thumb_url": f"{base}/companion/{gid}/member/thumb.jpg",
            }
        )

    return {
        "shop_id": shop_id,
        "shop": cfg["name"],
        "source_url": f"{base}/pc/companion.php",
        "fetched_at": datetime.now(JST).isoformat(timespec="seconds"),
        "member_login": {
            "id": cfg["member_id"],
            "pass": cfg["member_pw"],
            "note": "掲示板等で共有されている会員ログイン",
        },
        "mark_meaning": cfg["mark_meaning"],
        "count": len(girls),
        "nn_count": sum(1 for g in girls if g["nn"]),
        "girls": girls,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shop", choices=sorted(SHOPS), default="")
    args = parser.parse_args()
    targets = [args.shop] if args.shop else list(SHOPS)
    for shop_id in targets:
        cfg = SHOPS[shop_id]
        print(f"scrape {shop_id} ...")
        payload = scrape_shop(shop_id, cfg)
        out_dir = ROOT / "data" / shop_id
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "member_nn.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        docs = ROOT / "docs" / "data" / f"{shop_id}_member_nn.json"
        docs.parent.mkdir(parents=True, exist_ok=True)
        docs.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"  {payload['shop']}: {payload['count']}人 / NNマーク {payload['nn_count']}人 → {docs}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
