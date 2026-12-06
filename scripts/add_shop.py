#!/usr/bin/env python3
"""新規店舗を data/shops.json に登録し、data/{id}/ を用意する。

例:
  python3 scripts/add_shop.py \\
    --id sakura --name 'さくら' --short-name 'さくら' \\
    --fujoho-id 12345 \\
    --bakusai-url 'https://bakusai.com/thr_res/.../p=1/' \\
    --official 'https://example.com/' \\
    --placeholders 太郎,花子
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shops_lib import (  # noqa: E402
    ensure_shop_dirs,
    load_shops,
    normalize_shop,
    save_shops,
)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--id", required=True, help="英小文字 id（例: ayame）")
    p.add_argument("--name", required=True, help="正式店名")
    p.add_argument("--short-name", default="", help="切替チップ用の短い名前")
    p.add_argument("--area", default="日暮里")
    p.add_argument(
        "--category",
        default="デリヘル",
        choices=["デリヘル", "ソープ", "メンエス"],
        help="店舗カテゴリ（切替UIの分组）",
    )
    p.add_argument("--fujoho-id", required=True)
    p.add_argument("--bakusai-url", required=True, help="爆サイ起点スレ URL")
    p.add_argument("--official", default="", help="公式サイト URL")
    p.add_argument(
        "--placeholders",
        default="",
        help="カンマ区切りの検索例（UI用）",
    )
    p.add_argument(
        "--photo-prefix",
        default=None,
        help="写真ファイル接頭辞（省略時は id 先頭1文字）",
    )
    args = p.parse_args()

    shops = load_shops()
    if any(s["id"] == args.id for s in shops):
        raise SystemExit(f"shop id already exists: {args.id}")

    placeholders = [x.strip() for x in args.placeholders.split(",") if x.strip()]
    raw = {
        "id": args.id,
        "fujoho_id": args.fujoho_id,
        "name": args.name,
        "short_name": args.short_name or args.name,
        "area": args.area,
        "category": args.category,
        "official": args.official,
        "bakusai_start_url": args.bakusai_url,
        "search_placeholders": placeholders,
    }
    if args.photo_prefix is not None:
        raw["photo_prefix"] = args.photo_prefix
        raw["staff_photo_prefix"] = f"{args.photo_prefix}s"

    shop = normalize_shop(raw)
    shops.append(shop)
    save_shops(shops)
    data_dir = ensure_shop_dirs(shop)
    print(f"registered {shop['id']} → data/shops.json")
    print(f"data dir {data_dir}")
    print("next:")
    print(f"  python3 collect_shop_data.py --shop {shop['id']}")
    print(f"  python3 build_from_local.py --shop {shop['id']}")
    print("  ASSUME_OK=1 SKIP_SYNC=1 ./scripts/publish.sh 'Add shop'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
