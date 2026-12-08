"""Product Hunt drafts, previews and (only after Juwen's yes) submissions for products.json.

    python ph_launch.py draft   ASSETS_DIR [--only id,id]    create or resume the drafts, attach images
    python ph_launch.py preview [--only id,id]               ask Product Hunt what a submit would do (nothing is submitted)
    python ph_launch.py table   OUT.md                       readable table of every draft and its preview
    python ph_launch.py submit  ID --approved "his words"    send the confirmation; refuses without --approved
    python ph_launch.py continue                             send every approved launch that can go now (daily task)
    python ph_launch.py status                               what Product Hunt has now

Rules (Product Hunt's own tool text + /hone launch):
- submit_launch is called WITHOUT a token first; that is a preview and changes nothing.
- The token is sent only after Juwen saw that preview and said yes; his words are stored in the ledger.
- At most one launch a day (Product Hunt allows two). Never the ads tools. Never a relaunch without a major update.
"""
from __future__ import annotations

import datetime
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ph_mcp  # noqa: E402

ROOT = HERE.parent
PRODUCTS = ROOT / "products.json"
LEDGER = ROOT / "ledger.json"
MAKER_ID = "10572600"
CARD_URL = "https://juw12.github.io/portfolio/assets/projects/{card}"


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load_products(only=None):
    products = json.loads(PRODUCTS.read_text(encoding="utf-8"))["products"]
    return [product for product in products if not only or product["id"] in only]


def load_ledger():
    return json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {}


def save_ledger(ledger):
    LEDGER.write_text(json.dumps(ledger, indent=1, ensure_ascii=False), encoding="utf-8")


def entry_for(ledger, product_id):
    return ledger.setdefault("producthunt", {}).setdefault(product_id, {})


def values_for(product):
    values = {
        "name": product["name"], "tagline": product["tagline"], "description": product["description"],
        "commentBody": product["comment_html"], "pricingType": product.get("pricing", "free"),
        "makerIds": [MAKER_ID], "topics": product["topics"], "openSource": bool(product["open_source"]),
        "soloMaker": True,
        "additionalLinks": ["https://github.com/juw12/" + product["repo"]] if product["open_source"] else [],
    }
    if product.get("ph_launch_date"):
        values["launchDate"] = product["ph_launch_date"]
    return values


def url_ok(url):
    proxy = ph_mcp.PROXY
    handlers = [urllib.request.ProxyHandler({"https": proxy, "http": proxy})] if proxy else []
    request = urllib.request.Request(url, headers={"User-Agent": ph_mcp.USER_AGENT}, method="HEAD")
    try:
        return urllib.request.build_opener(*handlers).open(request, timeout=30).status == 200
    except Exception:
        return False


def asset_id(result):
    asset = (result.get("data") or {}).get("asset") or {}
    return asset.get("id") if asset.get("status") == "ready" else None


def draft_one(product, assets_dir, ledger):
    entry = entry_for(ledger, product["id"])
    if entry.get("status") in ("scheduled", "submitted", "live"):
        return entry
    context = ph_mcp.call("get_launch_context", {"url": product["url"], **({"launch_date": product["ph_launch_date"]} if product.get("ph_launch_date") else {})})
    info = (context.get("data") or {}).get("context") or {}
    entry["checked"] = now()
    entry["resolution"] = info.get("resolution")
    entry["eligible"] = (info.get("eligibility") or {}).get("eligible")
    entry["date_available"] = (info.get("date") or {}).get("available") if product.get("ph_launch_date") else None
    if info.get("resolution") not in ("new_product", None) and not info.get("draft"):
        entry["status"] = "needs-you"
        entry["note"] = "Product Hunt already knows this link: " + str(info.get("next_step"))[:300]
        return entry
    started = ph_mcp.call("start_launch", {"url": product["url"], "values": values_for(product), "idempotency_key": f"hone-launch-{product['id']}-v1"})
    data = started.get("data") or {}
    if not data.get("launch_id"):
        entry["status"] = "failed"
        entry["note"] = json.dumps(started)[:400]
        return entry
    launch_id = data["launch_id"]
    entry.update({"launch_id": launch_id, "status": data.get("status", "draft"), "draft_url": data.get("url"), "launch_date": product.get("ph_launch_date"), "url": product["url"]})
    if (entry.get("images") or {}).get("outcome") == "applied":
        entry["updated"] = now()
        return entry  # images are already on the draft; a second update with the same key only reports an error
    folder = Path(assets_dir) / product["id"]
    gallery, notes = [], []
    thumb = None
    if (folder / "thumb.png").exists():
        thumb = asset_id(ph_mcp.upload(launch_id, "thumbnail", folder / "thumb.png", f"hone-launch-{product['id']}-thumb-v1"))
    if product.get("card") and url_ok(CARD_URL.format(card=product["card"])):
        card = asset_id(ph_mcp.call("prepare_launch_asset", {"launch_id": launch_id, "kind": "gallery", "source_url": CARD_URL.format(card=product["card"]), "idempotency_key": f"hone-launch-{product['id']}-card-v1"}))
        if card:
            gallery.append(card)
    else:
        notes.append("no portfolio card")
    if (folder / "shot.png").exists():
        shot = asset_id(ph_mcp.upload(launch_id, "gallery", folder / "shot.png", f"hone-launch-{product['id']}-shot-v1"))
        if shot:
            gallery.append(shot)
    changes = {}
    if thumb:
        changes["thumbnailAssetId"] = thumb
    if gallery:
        changes["galleryAssetIds"] = gallery
    if changes:
        current = ph_mcp.call("get_launch", {"launch_id": launch_id})
        revision = (current.get("data") or {}).get("revision", data.get("revision"))
        updated = ph_mcp.call("update_launch", {"launch_id": launch_id, "changes": changes, "expected_revision": str(revision), "idempotency_key": f"hone-launch-{product['id']}-images-v1"})
        entry["images"] = {"thumbnail": bool(thumb), "gallery": len(gallery), "outcome": (updated.get("data") or {}).get("outcome") or updated.get("status") or str(updated)[:200]}
    entry["notes"] = notes
    entry["updated"] = now()
    return entry


def preview_one(product, ledger):
    entry = entry_for(ledger, product["id"])
    if not entry.get("launch_id") or entry.get("status") != "draft":
        return entry
    result = ph_mcp.call("submit_launch", {"launch_id": entry["launch_id"], "idempotency_key": f"hone-launch-{product['id']}-preview-{datetime.date.today().isoformat()}", "preview": True})
    data = result.get("data") or result
    kept = {"outcome": data.get("outcome") or result.get("status"), "at": now()}
    for key in ("warnings", "side_effects", "blockers", "errors", "message", "assessment"):
        if data.get(key):
            kept[key] = data[key]
    preview = data.get("preview") or {}
    submit = preview.get("submit") if isinstance(preview, dict) else None
    if submit:
        post = submit.get("post") or {}
        kept["submit"] = {"product": submit.get("product"), "launch": submit.get("launch"), "name": post.get("name"), "tagline": post.get("tagline"), "url": post.get("url")}
    if data.get("reasons"):
        kept["reasons"] = data["reasons"]
    entry["preview"] = kept  # the confirmation token is deliberately not stored
    return entry


def table(out_path, ledger):
    products = load_products()
    rows = ["| # | Day (Pacific) | Product | Tagline | State | Optional hints from Product Hunt | Draft |", "|---|---|---|---|---|---|---|"]
    ordered = sorted(products, key=lambda product: product.get("ph_launch_date") or "9999")
    words = {"needs_confirmation": "approved, not sent yet" if ledger.get("approval") else "ready, waits for your yes",
             "draft": "draft, no preview yet"}
    for number, product in enumerate(ordered, 1):
        entry = ledger.get("producthunt", {}).get(product["id"], {})
        preview = entry.get("preview", {})
        state = preview.get("outcome", entry.get("status", "not drafted"))
        state = words.get(state, state)
        if entry.get("status") in ("scheduled", "submitted", "live"):
            state = entry["status"] + " (launch " + str(entry.get("launch_id")) + ")"
        hints = [str(warning.get("code", warning)) if isinstance(warning, dict) else str(warning)[:40] for warning in preview.get("warnings") or []]
        if "choose_launch_date" in hints:
            hints.remove("choose_launch_date")
            if not product.get("ph_launch_date"):
                state += ("; no day yet: the daily task gives it one when Product Hunt opens that day" if ledger.get("approval")
                          else "; no day yet, so a yes would only make its page (not public)")
        rows.append(f"| {number} | {product.get('ph_launch_date') or 'no day yet'} | [{product['name']}]({product['url']}) | {product['tagline']} | {state} | {', '.join(hints).replace('_', ' ')} | {entry.get('draft_url', '')} |")
    head = (
        "# Product Hunt drafts and previews\n\n"
        "A row that says scheduled is submitted and goes public on its day; every other row is still a private draft "
        "(the Draft link opens it when you are signed in). Scheduled is not launched: nothing is public before its day.\n\n"
        "What a yes does for a row with a day, in Product Hunt's own words: creates the launch, public on that day at 00:00 "
        "Pacific time; adds your upvote; creates the product page; adds you as maker; posts and pins the first comment.\n\n"
    )
    Path(out_path).write_text(head + "\n".join(rows) + "\n", encoding="utf-8")


def submit_one(product_id, approved, ledger):
    if not approved or len(approved.strip()) < 2:
        raise SystemExit("refused: --approved \"<Juwen's own words>\" is required; a preview is not an approval")
    product = load_products({product_id})[0]
    entry = entry_for(ledger, product_id)
    first = ph_mcp.call("submit_launch", {"launch_id": entry["launch_id"], "idempotency_key": f"hone-launch-{product_id}-submit-preview-{datetime.date.today().isoformat()}"})
    data = first.get("data") or first
    token = data.get("confirmation_token")
    if data.get("outcome") != "needs_confirmation" or not token:
        entry["submit"] = {"outcome": data.get("outcome"), "at": now(), "detail": json.dumps(data)[:400]}
        return entry
    planned = (((data.get("preview") or {}).get("submit") or {}).get("launch") or {}).get("date")
    if planned != product.get("ph_launch_date"):
        entry["submit"] = {"outcome": "held", "at": now(), "detail": f"preview says day {planned}, products.json says {product.get('ph_launch_date')}; nothing sent"}
        return entry
    second = ph_mcp.call("submit_launch", {"launch_id": entry["launch_id"], "idempotency_key": f"hone-launch-{product_id}-submit-v1", "confirmation_token": token})
    result = second.get("data") or second
    entry["submit"] = {"outcome": result.get("outcome") or second.get("status"), "at": now(), "approved_words": approved}
    if result.get("launch_id"):
        entry["launch_id"] = result["launch_id"]
        entry["status"] = result.get("status", "scheduled")
    return entry


HOLIDAYS = {"12-24", "12-25", "12-31", "01-01"}


def save_products_date(product_id, date):
    catalog = json.loads(PRODUCTS.read_text(encoding="utf-8"))
    for product in catalog["products"]:
        if product["id"] == product_id:
            product["ph_launch_date"] = date
    with open(PRODUCTS, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(catalog, indent=1, ensure_ascii=False) + "\n")


def next_day(taken):
    day = datetime.date.fromisoformat(max(taken)) + datetime.timedelta(days=1)
    while day.isoformat()[5:] in HOLIDAYS or day.isoformat() in taken:
        day += datetime.timedelta(days=1)
    return day.isoformat()


def continue_all(approved, ledger):
    """Send every approved launch that can go now: dated drafts first, then give undated drafts the next free day
    once Product Hunt's date range reaches it. Safe to run every day; a product already scheduled is skipped."""
    if not approved or len(approved.strip()) < 2:
        raise SystemExit("refused: no approval on record (ledger 'approval' or --approved \"<Juwen's own words>\")")
    ledger.setdefault("approval", {"words": approved, "at": now(), "scope": "every product in products.json, one launch a day"})
    lines = []
    products = sorted(load_products(), key=lambda product: product.get("ph_launch_date") or "9999")
    taken = {product["ph_launch_date"] for product in products if product.get("ph_launch_date")}
    for product in products:
        entry = entry_for(ledger, product["id"])
        if entry.get("status") in ("scheduled", "submitted", "live"):
            continue
        if not entry.get("launch_id"):
            lines.append(f"{product['id']} skipped: no draft")
            continue
        if not product.get("ph_launch_date"):
            day = next_day(taken)
            context = ph_mcp.call("get_launch_context", {"url": product["url"], "launch_date": day})
            date_info = (((context.get("data") or {}).get("context") or {}).get("date") or {})
            if not date_info.get("available"):
                lines.append(f"{product['id']} waits: {day} is not open yet ({'; '.join(date_info.get('errors') or [])[:90]})")
                break  # later products need later days
            current = ph_mcp.call("get_launch", {"launch_id": entry["launch_id"]})
            revision = (current.get("data") or {}).get("revision")
            updated = ph_mcp.call("update_launch", {"launch_id": entry["launch_id"], "changes": {"launchDate": day}, "expected_revision": str(revision), "idempotency_key": f"hone-launch-{product['id']}-day-{day}"})
            outcome = (updated.get("data") or {}).get("outcome") or updated.get("status")
            if outcome not in ("applied", "ok", "unchanged"):
                lines.append(f"{product['id']} day {day} not set: {json.dumps(updated)[:200]}")
                break
            product["ph_launch_date"] = day
            taken.add(day)
            entry["launch_date"] = day
            save_products_date(product["id"], day)
            save_ledger(ledger)
        submit_one(product["id"], approved, ledger)
        save_ledger(ledger)
        result = entry.get("submit") or {}
        lines.append(f"{product['id']} {product.get('ph_launch_date')} {result.get('outcome')} {entry.get('status')} {entry.get('launch_id')} {result.get('detail', '')}")
        if result.get("outcome") != "applied":
            break  # stop at the first refusal instead of sending the same error many times
    return lines


def main(argv):
    only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
    ledger = load_ledger()
    command = argv[0] if argv else ""
    if command == "draft":
        for product in load_products(only):
            entry = draft_one(product, argv[1], ledger)
            save_ledger(ledger)
            print(product["id"], entry.get("status"), entry.get("launch_id"), entry.get("images"), entry.get("note", ""), flush=True)
    elif command == "preview":
        for product in load_products(only):
            entry = preview_one(product, ledger)
            save_ledger(ledger)
            print(product["id"], (entry.get("preview") or {}).get("outcome"), flush=True)
    elif command == "table":
        table(argv[1], ledger)
    elif command == "submit":
        approved = argv[argv.index("--approved") + 1] if "--approved" in argv else ""
        entry = submit_one(argv[1], approved, ledger)
        save_ledger(ledger)
        print(json.dumps(entry.get("submit"), indent=1))
    elif command == "continue":
        approved = argv[argv.index("--approved") + 1] if "--approved" in argv else (ledger.get("approval") or {}).get("words", "")
        for line in continue_all(approved, ledger):
            print(line, flush=True)
    elif command == "status":
        print(json.dumps(ph_mcp.call("list_my_launches", {}), indent=1))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
