#!/usr/bin/env python3
"""店舗レジストリ: data/shops.json を唯一の店舗定義とする。

新規店舗は shops.json に1行足す → collect → build → 公開、の流れ。
コード側に店舗名をハードコードしない。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SHOPS_PATH = DATA / "shops.json"


def load_shops(path: Path | None = None) -> list[dict]:
    p = path or SHOPS_PATH
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("shops.json must be a JSON array")
    return [normalize_shop(s) for s in raw]


def load_shop_map(path: Path | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in load_shops(path)}


def normalize_shop(raw: dict) -> dict:
    """欠落フィールドを fujoho_id / id から補完した店舗定義を返す。"""
    if not raw.get("id"):
        raise ValueError("shop requires id")
    shop_id = str(raw["id"]).strip()
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", shop_id):
        raise ValueError(f"invalid shop id {shop_id!r} (use lowercase snake)")

    fujoho_id = str(raw.get("fujoho_id") or "").strip()
    data_dir = str(raw.get("data_dir") or shop_id).strip()
    cache_dir = str(raw.get("cache_dir") or f"mire_work/cache_{shop_id}").strip()

    source_url = (raw.get("source_url") or "").strip()
    if not source_url and fujoho_id:
        source_url = f"https://fujoho.jp/index.php?p=shop_info&id={fujoho_id}"

    weekly = (raw.get("weekly_url") or raw.get("weekly") or "").strip()
    if not weekly and fujoho_id:
        weekly = f"https://fujoho.jp/index.php?p=shop_info_weekly&id={fujoho_id}&h=ON"

    staff = (raw.get("staff_url") or raw.get("staff") or "").strip()
    if not staff and fujoho_id:
        staff = f"https://fujoho.jp/index.php?p=shop_girl_list&id={fujoho_id}"

    official = (raw.get("official") or source_url or "").strip()
    bakusai = (raw.get("bakusai_start_url") or raw.get("bakusai") or "").strip()

    # 写真プレフィックス: 未指定なら id 先頭1文字 / 在籍は +s
    photo_prefix = raw.get("photo_prefix")
    if photo_prefix is None:
        photo_prefix = "" if shop_id == "bra" else shop_id[:1]
    staff_photo_prefix = raw.get("staff_photo_prefix")
    if staff_photo_prefix is None:
        staff_photo_prefix = "s" if shop_id == "bra" else f"{photo_prefix}s"

    category = (raw.get("category") or "").strip()
    if category not in {"デリヘル", "ソープ", "メンエス"}:
        # 未指定時のざっくり推定（明示 category を優先）
        area = (raw.get("area") or "").strip()
        name = (raw.get("name") or shop_id).strip()
        if "吉原" in area or "ソープ" in name:
            category = "ソープ"
        elif "メンエス" in name or "エステ" in name or shop_id == "noblesse":
            category = "メンエス"
        else:
            category = "デリヘル"

    out = {
        "id": shop_id,
        "fujoho_id": fujoho_id,
        "name": (raw.get("name") or shop_id).strip(),
        "short_name": (raw.get("short_name") or raw.get("name") or shop_id).strip(),
        "area": (raw.get("area") or "").strip(),
        "category": category,
        "official": official,
        "source_url": source_url,
        "staff_url": staff,
        "weekly_url": weekly,
        "bakusai_start_url": bakusai,
        "cache_dir": cache_dir,
        "data_dir": data_dir,
        "photo_prefix": str(photo_prefix),
        "staff_photo_prefix": str(staff_photo_prefix),
        "search_placeholders": list(raw.get("search_placeholders") or []),
        # build_from_local 互換エイリアス
        "staff": staff,
        "weekly": weekly,
        "bakusai": bakusai,
    }
    oj = str(raw.get("osusumejou_id") or "").strip()
    if oj:
        out["osusumejou_id"] = oj
    return out


def save_shops(shops: list[dict], path: Path | None = None) -> None:
    """正規化前の保存用フィールドだけ書き戻す（人間が編集しやすい形）。"""
    p = path or SHOPS_PATH
    out = []
    for s in shops:
        n = normalize_shop(s)
        row = {
            "id": n["id"],
            "fujoho_id": n["fujoho_id"],
            "name": n["name"],
            "short_name": n["short_name"],
            "area": n["area"],
            "category": n["category"],
            "official": n["official"],
            "source_url": n["source_url"],
            "staff_url": n["staff_url"],
            "weekly_url": n["weekly_url"],
            "bakusai_start_url": n["bakusai_start_url"],
            "cache_dir": n["cache_dir"],
            "data_dir": n["data_dir"],
            "photo_prefix": n["photo_prefix"],
            "staff_photo_prefix": n["staff_photo_prefix"],
            "search_placeholders": n["search_placeholders"],
        }
        if n.get("osusumejou_id"):
            row["osusumejou_id"] = n["osusumejou_id"]
        out.append(row)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


CATEGORY_ORDER = ("デリヘル", "ソープ", "メンエス")


def docs_shops_index(shops: list[dict] | None = None) -> list[dict]:
    rows = shops if shops is not None else load_shops()
    ranked = sorted(
        enumerate(rows),
        key=lambda pair: (
            CATEGORY_ORDER.index(pair[1]["category"])
            if pair[1].get("category") in CATEGORY_ORDER
            else 99,
            pair[0],
        ),
    )
    return [
        {
            "id": s["id"],
            "name": s["name"],
            "short_name": s["short_name"],
            "area": s["area"],
            "category": s.get("category") or "デリヘル",
            "data_file": f"{s['id']}.json",
            "search_placeholders": list(s.get("search_placeholders") or []),
        }
        for _, s in ranked
    ]


def ensure_shop_dirs(shop: dict) -> Path:
    data_dir = DATA / shop["data_dir"]
    data_dir.mkdir(parents=True, exist_ok=True)
    cache = ROOT / shop["cache_dir"]
    cache.mkdir(parents=True, exist_ok=True)
    return data_dir
