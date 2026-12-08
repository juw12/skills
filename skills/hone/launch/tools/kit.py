"""Paste kit for the marketplaces that need Juwen himself (his sign-in, his e-mail or a human check).

    python kit.py OUT.md ASSETS_DIR [--only id,id]

Writes one block per product (name, tagline, short and long text, link, source, logo and screenshot files)
under a list of the by-hand sites from marketplaces.json. Nothing is sent anywhere.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def long_text(product):
    parts = [product["description"], product.get("why", ""), (product.get("limits", "") + " " + product.get("try_it", "")).strip()]
    return "\n\n".join(part.strip() for part in parts if part and part.strip())


def build(out_path, assets_dir, only=None):
    catalog = json.loads((ROOT / "products.json").read_text(encoding="utf-8"))
    sites = json.loads((ROOT / "marketplaces.json").read_text(encoding="utf-8"))["sites"]
    by_hand = [site for site in sites if site["route"].startswith("his") or site["id"] == "peerpush"]
    lines = [
        "# Launch kit: the sites that need you", "",
        "Each of these needs your own sign-in, your e-mail or a human check, so they are yours to send.",
        "Keep to the cap in the last column. One listing per product per site.", "",
        "| Site | Link | Cost | Why it is yours | Good for | At most per day |", "|---|---|---|---|---|---|",
    ]
    for site in by_hand:
        lines.append(f"| {site['name']} | {site['url']} | {site['cost']} | {site['sign_in']} | {site['fit']} | {site['cap_per_day']} |")
    lines += ["", "## Products", ""]
    products = [product for product in catalog["products"] if not only or product["id"] in only]
    for product in sorted(products, key=lambda item: item.get("ph_launch_date") or "9999"):
        folder = Path(assets_dir) / product["id"]
        lines += [
            f"### {product['name']}", "",
            f"- Link: {product['url']}",
            f"- Tagline ({len(product['tagline'])} characters): {product['tagline']}",
            f"- Category: {product.get('tinylaunch_category', '')}",
            f"- Price: free" + (f"; source: https://github.com/juw12/{product['repo']}" if product.get("open_source") else ""),
            f"- Logo: `{folder / 'thumb.png'}`",
            f"- Screenshot: `{folder / 'shot.png'}`", "",
            "Short text:", "", "> " + product["description"], "",
            "Long text:", "",
        ]
        lines += ["> " + paragraph for paragraph in long_text(product).split("\n\n")]
        lines.append("")
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(products), len(by_hand)


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if len(arguments) < 2:
        raise SystemExit(__doc__)
    chosen = set(arguments[arguments.index("--only") + 1].split(",")) if "--only" in arguments else None
    print(build(arguments[0], arguments[1], chosen))
