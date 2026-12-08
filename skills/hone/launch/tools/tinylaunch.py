"""TinyLaunch through its public agent API (guide: https://www.tinylaunch.com/llms.txt).

    python tinylaunch.py dates                          free Mondays that still have places (public, no sign-in)
    python tinylaunch.py plan OUT.md [--per-week 1]     which product would go on which Monday (nothing is sent)
    python tinylaunch.py send ID --date YYYY-MM-DD --approved "his words" --token ACCESS_TOKEN ASSETS_DIR
                                                        create the startup and book the FREE launch

Rules (their guide + /hone launch):
- Juwen picks free or premium himself and says go on the final summary before anything is created.
  /hone never pays, so `send` only books the free launch and refuses without --approved.
- The access token comes from his e-mail code (POST /auth/request-code, then /auth/verify). It lasts about an hour
  and is never written to disk. The ledger keeps ids and dates only.
- At most --per-week products in one weekly window. The site refuses a second launch from one account on the
  same date, so the default is 1. Booking is done by tinylaunch_web.py (web form, GitHub sign-in).
- `dates` and `plan` were run on 2026-12-03. `send` follows the guide's field shapes but has NOT been run yet.
"""
from __future__ import annotations

import base64
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PRODUCTS = ROOT / "products.json"
LEDGER = ROOT / "ledger.json"
API = "https://www.tinylaunch.com/api/v1"
USER_AGENT = "hone-launch/1.0 (assistant acting for github.com/juw12)"
PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")


def call(method, path, body=None, token=None):
    handlers = [urllib.request.ProxyHandler({"https": PROXY, "http": PROXY})] if PROXY else []
    headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.build_opener(*handlers).open(request, timeout=60) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as error:
        text = error.read().decode("utf-8", "replace")
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, {"error": "http_" + str(error.code), "detail": text[:300]}


def free_dates(pages=3):
    found = []
    for page in range(pages):
        status, data = call("GET", f"/launch-dates?offset={page * 10}")
        if status != 200:
            break
        found += [window for window in data.get("windows", []) if window.get("bookable_free")]
        if data.get("next_offset") is None:
            break
    return found


def load_products():
    return json.loads(PRODUCTS.read_text(encoding="utf-8"))["products"]


def ordered_products():
    return sorted(load_products(), key=lambda product: product.get("ph_launch_date") or "9999")


def plan(per_week=1):
    dates = [window["date"] for window in free_dates()]
    rows = []
    for index, product in enumerate(ordered_products()):
        week = index // per_week
        date = dates[week] if week < len(dates) else None
        rows.append({"id": product["id"], "name": product["name"], "tagline": product["tagline"],
                     "category": product.get("tinylaunch_category"), "date": date})
    return rows


def write_plan(out_path, per_week=1):
    rows = plan(per_week)
    lines = [
        "# TinyLaunch plan (nothing is sent yet)", "",
        f"Free weekly launch only, at most {per_week} products per Monday. Dates were free when this was written "
        f"({datetime.date.today().isoformat()}); a place can fill before it is booked.", "",
        "| Monday | Product | Tagline | Category |", "|---|---|---|---|",
    ]
    for row in rows:
        lines.append(f"| {row['date'] or 'later (no free date listed yet)'} | {row['name']} | {row['tagline']} | {row['category']} |")
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows


def description_html(product):
    parts = [product["description"], product.get("why", ""), (product.get("limits", "") + " " + product.get("try_it", "")).strip()]
    html = "".join(f"<p>{escape(part.strip(), quote=False)}</p>" for part in parts if part and part.strip())
    if product.get("open_source"):
        html += f"<p>Source code: https://github.com/juw12/{product['repo']}</p>"
    return html


def send(product_id, date, approved, token, assets_dir):
    if not approved or len(approved.strip()) < 2:
        raise SystemExit("refused: --approved \"<Juwen's own words>\" is required (he picks free and says go first)")
    product = next(product for product in load_products() if product["id"] == product_id)
    ledger = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {}
    entry = ledger.setdefault("tinylaunch", {}).setdefault(product_id, {})
    if entry.get("launch_id"):
        raise SystemExit(f"{product_id} already has TinyLaunch launch {entry['launch_id']}; never re-sent")
    _, categories = call("GET", "/categories")
    category_id = next(item["id"] for item in categories["categories"] if item["category_name"] == product["tinylaunch_category"])
    if not entry.get("startup_id"):
        logo = Path(assets_dir) / product_id / "thumb.png"
        status, startup = call("POST", "/startups", {
            "name": product["name"], "tagline": product["tagline"], "description": description_html(product),
            "url": product["url"], "category_id": category_id,
            "logo": {"filename": "logo.png", "content_base64": base64.b64encode(logo.read_bytes()).decode("ascii")},
        }, token)
        if status != 201:
            raise SystemExit(f"startup not created ({status}): {startup}")
        entry.update({"startup_id": startup["id"], "slug": startup.get("slug")})
        LEDGER.write_text(json.dumps(ledger, indent=1, ensure_ascii=False), encoding="utf-8")
    status, launch = call("POST", "/launches", {"startup_id": entry["startup_id"], "date": date}, token)
    if status != 201:
        raise SystemExit(f"launch not booked ({status}): {launch}")
    entry.update({"launch_id": launch["id"], "date": launch.get("date"), "premium": launch.get("premium"),
                  "url": f"https://www.tinylaunch.com/launch/{launch['id']}", "approved": approved,
                  "sent": datetime.datetime.now().astimezone().isoformat(timespec="seconds")})
    LEDGER.write_text(json.dumps(ledger, indent=1, ensure_ascii=False), encoding="utf-8")
    return entry


def option(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def main(args):
    if not args:
        raise SystemExit(__doc__)
    command = args[0]
    if command == "dates":
        for window in free_dates():
            print(window["date"], window["available_slots"], "free places")
    elif command == "plan":
        for row in write_plan(args[1], int(option(args, "--per-week", 1))):
            print(row["date"], row["id"], row["category"])
    elif command == "send":
        print(json.dumps(send(args[1], option(args, "--date"), option(args, "--approved"), option(args, "--token"), args[-1]), indent=1))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
