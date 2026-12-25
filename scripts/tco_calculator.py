#!/usr/bin/env python3
"""Transparent small-catalog TCO calculator for Prisync and alternatives.

Reads verified vendor pricing tiers from data/vendors.json and computes the
lowest qualifying plan cost for any SKU count, competitor multiplier, and
feature requirement (API, MAP monitoring, dynamic repricing).

Zero third-party dependencies (Python 3.9+ stdlib only).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "vendors.json"


def load_vendors(path: Path = DATA_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def evaluate_vendor(
    vendor: dict[str, Any],
    skus: int,
    competitors: int = 3,
    need_api: bool = False,
    need_map: bool = False,
    need_repricing: bool = False,
    billing: str = "monthly",
) -> dict[str, Any]:
    """Return the lowest qualifying tier and monthly equivalent cost."""
    model = vendor["pricing_model"]
    total_urls = skus * competitors

    if model == "url_based_calculator":
        tier_hint = "Premium (calculator)" if need_api else ("Basic (calculator)" if need_map else "Starter/Basic (calculator)")
        return {
            "vendor": vendor["name"],
            "tier": tier_hint,
            "monthly_usd": None,
            "display_cost": f"Calculator ({total_urls:,} URLs)",
            "unit_count": total_urls,
            "note": f"{skus:,} SKUs x {competitors} competitors = {total_urls:,} billable URLs",
        }

    if model == "custom_from_floor":
        floor = vendor.get("floor_eur", 599)
        return {
            "vendor": vendor["name"],
            "tier": "Growth (custom)",
            "monthly_usd": None,
            "display_cost": f"From EUR {floor:,}/mo",
            "unit_count": skus,
            "note": "Custom quote starting from EUR 599/mo",
        }

    if model == "custom_quote":
        return {
            "vendor": vendor["name"],
            "tier": "Enterprise (quote)",
            "monthly_usd": None,
            "display_cost": "Custom quote",
            "unit_count": skus,
            "note": "Sales demo and custom contract required",
        }

    surcharge_pct = vendor.get("api_surcharge_pct", 0) if need_api else 0

    for tier in vendor.get("tiers", []):
        if model == "sku_based":
            if skus > tier["max_skus"]:
                continue
            max_comp = tier.get("max_competitors_per_sku")
            if max_comp is not None and competitors > max_comp:
                continue
        elif model == "page_based":
            if total_urls > tier["max_pages"]:
                continue
            # Ecommerce price/stock tracking requires extraction on WebsiteChange
            if not tier.get("has_price_stock_extraction", False):
                continue

        if need_api and not tier.get("has_api", False):
            continue
        if need_map and not tier.get("has_map", False):
            continue
        if need_repricing and not tier.get("has_repricing", False):
            continue

        base = tier["annual_monthly_equiv_usd"] if billing == "annual" else tier["monthly_usd"]
        final_monthly = round(base * (1.0 + surcharge_pct / 100.0), 2)
        surcharge_note = f" (incl. +{surcharge_pct}% API fee)" if surcharge_pct > 0 else ""
        if final_monthly == int(final_monthly):
            cost_str = f"${int(final_monthly):,}/mo{surcharge_note}"
        else:
            cost_str = f"${final_monthly:,.2f}/mo{surcharge_note}"

        return {
            "vendor": vendor["name"],
            "tier": tier["name"],
            "monthly_usd": final_monthly,
            "display_cost": cost_str,
            "unit_count": total_urls if model == "page_based" else skus,
            "note": f"Up to {tier.get('max_pages', tier.get('max_skus')):,} {'pages' if model == 'page_based' else 'SKUs'}",
        }

    reasons = []
    if need_repricing:
        reasons.append("no automated repricing")
    if need_map:
        reasons.append("no MAP tier")
    if need_api:
        reasons.append("no qualifying API tier")
    if not reasons:
        reasons.append(f"exceeds published self-serve cap ({total_urls:,} pages)" if model == "page_based" else f"exceeds published self-serve cap ({skus:,} SKUs)")

    return {
        "vendor": vendor["name"],
        "tier": "Not supported / custom",
        "monthly_usd": None,
        "display_cost": "N/A",
        "unit_count": total_urls if model == "page_based" else skus,
        "note": "; ".join(reasons),
    }


def run_benchmark(data: dict[str, Any], billing: str = "monthly") -> list[dict[str, Any]]:
    scenarios = [
        {"label": "50 SKUs, 3 competitors, no API", "skus": 50, "competitors": 3, "need_api": False, "need_map": False, "need_repricing": False},
        {"label": "100 SKUs, 3 competitors, no API", "skus": 100, "competitors": 3, "need_api": False, "need_map": False, "need_repricing": False},
        {"label": "500 SKUs, 3 competitors, no API", "skus": 500, "competitors": 3, "need_api": False, "need_map": False, "need_repricing": False},
        {"label": "500 SKUs, 3 competitors + API", "skus": 500, "competitors": 3, "need_api": True, "need_map": False, "need_repricing": False},
        {"label": "500 SKUs, 3 competitors + MAP + API", "skus": 500, "competitors": 3, "need_api": True, "need_map": True, "need_repricing": False},
        {"label": "500 SKUs, 3 competitors + Repricing", "skus": 500, "competitors": 3, "need_api": False, "need_map": False, "need_repricing": True},
    ]
    rows = []
    for sc in scenarios:
        res = {"scenario": sc["label"], "results": {}}
        for vendor in data["vendors"]:
            r = evaluate_vendor(
                vendor,
                skus=sc["skus"],
                competitors=sc["competitors"],
                need_api=sc["need_api"],
                need_map=sc["need_map"],
                need_repricing=sc["need_repricing"],
                billing=billing,
            )
            res["results"][vendor["id"]] = r
        rows.append(res)
    return rows


def format_benchmark_markdown(rows: list[dict[str, Any]]) -> str:
    cols = ["prisync", "pricesentry", "pricefy", "price2spy", "websitechange", "priceshape"]
    headers = ["Scenario", "Prisync", "PriceSentry", "Pricefy", "Price2Spy", "WebsiteChange", "PriceShape"]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        cells = [row["scenario"]]
        for cid in cols:
            r = row["results"][cid]
            cells.append(r["display_cost"])
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compute monthly or annual TCO across Prisync and alternatives for small ecommerce catalogs."
    )
    parser.add_argument("--skus", type=int, default=500, help="Number of products/SKUs to track (default: 500)")
    parser.add_argument("--competitors", type=int, default=3, help="Average competitor sites per SKU (default: 3)")
    parser.add_argument("--need-api", action="store_true", help="Require REST/read API access")
    parser.add_argument("--need-map", action="store_true", help="Require MAP / MSRP monitoring")
    parser.add_argument("--need-repricing", action="store_true", help="Require automated dynamic repricing")
    parser.add_argument("--billing", choices=("monthly", "annual"), default="monthly", help="Billing cycle (default: monthly)")
    parser.add_argument("--benchmark", action="store_true", help="Print the full 6-scenario benchmark table")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format")
    args = parser.parse_args()

    data = load_vendors()

    if args.benchmark:
        rows = run_benchmark(data, billing=args.billing)
        if args.format == "json":
            print(json.dumps({"verified_date": data["verified_date"], "billing": args.billing, "scenarios": rows}, indent=2))
        else:
            print(format_benchmark_markdown(rows))
        return 0

    results = [
        evaluate_vendor(
            v,
            skus=args.skus,
            competitors=args.competitors,
            need_api=args.need_api,
            need_map=args.need_map,
            need_repricing=args.need_repricing,
            billing=args.billing,
        )
        for v in data["vendors"]
    ]

    if args.format == "json":
        print(json.dumps({
            "verified_date": data["verified_date"],
            "skus": args.skus,
            "competitors": args.competitors,
            "total_urls": args.skus * args.competitors,
            "billing": args.billing,
            "results": results,
        }, indent=2))
        return 0

    print(f"Verified date: {data['verified_date']} | Catalog: {args.skus:,} SKUs x {args.competitors} competitors ({args.skus * args.competitors:,} URLs) | Billing: {args.billing}\n")
    print("| Tool | Qualifying Tier | Monthly Cost | Notes |")
    print("| --- | --- | --- | --- |")
    for r in results:
        print(f"| {r['vendor']} | {r['tier']} | {r['display_cost']} | {r['note']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
