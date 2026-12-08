"""PeerPush free queue for every product in products.json (official MCP create + claim in the automation browser).

    python peerpush_web.py book ASSETS_DIR --approved "his words" [--max N] [--only id,id]
        (ASSETS_DIR may be "-": the logo addresses are then read from launch/logos.json)
    python peerpush_web.py status

Route (PeerPush's own, see https://peerpush.com/agents): peerpush_create_product on their MCP server makes a
private, unclaimed draft and returns a claim link. The claim link is opened in the automation browser, where
Juwen is signed in to PeerPush with Google; then "Claim your product", "Next: choose options",
"Join the free queue", "Wait ~N days in queue". Only these buttons are ever pressed: no paid plan, no upvote.

Rules kept: create only with his words (--approved); one product = one create call, never repeated after an
unclear answer (the ledger then says "uncertain" and the run stops); at most 2 a run and 2 a calendar day, so
the products do not all leave the queue on the same day. The claim link is private: it is kept in ledger.json only until
the product is claimed, and never printed.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "ledger.json"
PRODUCTS = ROOT / "products.json"
MCP_URL = "https://peerpush.com/api/mcp"
CDP = "http://127.0.0.1:9474"
CARD_URL = "https://juw12.github.io/portfolio/assets/projects/{card}"
CONTACT_FILE = Path.home() / ".config" / "hone-grow" / "contact.txt"  # the user's own address; never in the repo
PER_RUN = 2
PER_DAY = 2  # the queue moves about 120 places a day; more than 2 a day would launch together and look like bulk


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_ledger(ledger):
    with open(LEDGER, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(ledger, handle, indent=1, ensure_ascii=False)
        handle.write("\n")


def opener():
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    handlers = [urllib.request.ProxyHandler({"https": proxy, "http": proxy})] if proxy else []
    return urllib.request.build_opener(*handlers)


def mcp_post(payload, session_id=None):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": "hone-launch (github.com/juw12)",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    request = urllib.request.Request(MCP_URL, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with opener().open(request, timeout=60) as response:
        raw = response.read().decode("utf-8", "replace")
        new_session = response.headers.get("Mcp-Session-Id")
        content_type = response.headers.get("Content-Type", "")
    if "event-stream" in content_type:
        data_lines = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")]
        return (json.loads(data_lines[-1]) if data_lines else {}), new_session
    return (json.loads(raw) if raw.strip() else {}), new_session


def mcp_call(tool, arguments):
    _, session_id = mcp_post({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "hone-launch", "version": "1"}},
    })
    try:
        mcp_post({"jsonrpc": "2.0", "method": "notifications/initialized"}, session_id)
    except Exception:
        pass
    answer, _ = mcp_post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}, session_id)
    return answer


def contact():
    address = CONTACT_FILE.read_text(encoding="utf-8").strip() if CONTACT_FILE.exists() else ""
    if "@" not in address:
        raise SystemExit(f"no contact address: write the one PeerPush may show into {CONTACT_FILE}")
    return address


def fields_for(product, assets_dir):
    meta_path = Path(assets_dir) / product["id"] / "meta.json"
    if meta_path.exists():
        meta = load(meta_path)
    else:
        meta = {"thumb_source": load(ROOT / "logos.json").get(product["id"], "")}
    parts = [product["description"], product.get("why", ""), (product.get("limits", "") + " " + product.get("try_it", "")).strip()]
    fields = {
        "name": product["name"][:40],
        "tagline": product["tagline"][:60],
        "description": "\n\n".join(part.strip() for part in parts if part and part.strip())[:5000],
        "websiteUrl": product["url"],
        "logoUrl": meta.get("thumb_source") or "",
        "contactEmail": contact(),
        "externalId": "hone-launch-" + product["id"],
    }
    if product.get("pricing") == "free":
        fields["pricingType"] = "Free"
    if product.get("card"):
        fields["screenshotUrls"] = [CARD_URL.format(card=product["card"])]
    return fields


def create(product, assets_dir, entry):
    fields = fields_for(product, assets_dir)
    if not fields["logoUrl"].startswith("http"):
        entry.update({"status": "skipped", "note": "no public logo address for PeerPush (logoUrl is required)", "at": now()})
        return entry
    entry.update({"status": "uncertain", "note": "create call sent, answer not read yet; do not repeat", "at": now()})
    return entry, fields


def claim_in_browser(page, entry):
    page.goto(entry["claim_url"], wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    body = page.inner_text("body")
    if "/user/products/" not in page.url and "/plans" not in page.url:
        if "Signed in as" not in body:
            raise RuntimeError("needs sign-in: the automation browser is not signed in to PeerPush")
        page.get_by_role("button", name=re.compile("Claim your product", re.I)).first.click()
        page.wait_for_url(re.compile(r"/user/products/.+/edit|/p/.+/plans"), timeout=45000)
        page.wait_for_timeout(3000)
    slug = re.search(r"/(?:user/products|p)/([^/?]+)", page.url)
    entry["slug"] = slug.group(1) if slug else None
    entry["status"] = "claimed"
    entry.pop("claim_url", None)
    return entry


def join_queue(page, entry):
    if "/plans" not in page.url:
        if "/edit" not in page.url:
            page.goto(f"https://peerpush.com/user/products/{entry['slug']}/edit?continueToPlans=true", wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
        page.get_by_role("button", name=re.compile("Next: choose options", re.I)).click()
        page.wait_for_url(re.compile(r"/plans"), timeout=45000)
        page.wait_for_timeout(3000)
    page.get_by_role("button", name=re.compile(r"^Join the free queue$", re.I)).click()
    page.wait_for_timeout(3000)
    page.get_by_role("button", name=re.compile(r"^Wait ~?\d+ days in queue$", re.I)).click()
    page.wait_for_url(re.compile(r"queue_notification|/p/[^/]+$"), timeout=45000)
    page.wait_for_timeout(4000)
    return read_queue(page, entry)


def read_queue(page, entry):
    body = re.sub(r"\s+", " ", page.inner_text("body"))
    position = re.search(r"#(\d+) in launch queue", body)
    estimate = re.search(r"Estimated launch: ([^.]*?)(?: Launch now| Open your|$)", body)
    if not position:
        raise RuntimeError("the page does not show a queue position")
    entry.update({
        "status": "in free queue",
        "queue_position": int(position.group(1)),
        "estimate": estimate.group(1).strip() if estimate else None,
        "url": f"https://peerpush.com/p/{entry['slug']}",
        "at": now(),
    })
    return entry


def book(assets_dir, approved, limit, only):
    from playwright.sync_api import sync_playwright

    if not approved.strip():
        print("refused: PeerPush creates a product only when the user asks; pass --approved with his words")
        return 1
    ledger = load(LEDGER)
    store = ledger.setdefault("peerpush", {})
    products = [product for product in load(PRODUCTS)["products"] if not only or product["id"] in only]
    products.sort(key=lambda product: not product.get("queue_first"))  # stable: flagged ones go first
    today = now()[:10]
    queued_today = sum(1 for entry in store.values()
                       if entry.get("status") == "in free queue" and str(entry.get("at", "")).startswith(today))
    limit = min(limit, PER_DAY - queued_today)
    if limit <= 0:
        print(f"waits: {queued_today} already queued today (cap {PER_DAY} a day); next ones tomorrow", flush=True)
        return 0
    done_this_run = 0
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(CDP)
        page = browser.contexts[0].pages[0]
        page.set_default_timeout(30000)
        for product in products:
            entry = store.setdefault(product["id"], {})
            if entry.get("status") in ("in free queue", "skipped"):
                continue
            if done_this_run >= limit:
                break
            try:
                if entry.get("status") == "uncertain":
                    print(product["id"], "STOPPED: an earlier create call has no clear answer; check peerpush.com/user/products by hand before any new call", flush=True)
                    break
                if not entry.get("product_id"):
                    made = create(product, assets_dir, entry)
                    if isinstance(made, dict):
                        save_ledger(ledger)
                        print(product["id"], "skipped:", entry["note"], flush=True)
                        continue
                    _, fields = made
                    save_ledger(ledger)
                    answer = mcp_call("peerpush_create_product", fields)
                    result = answer.get("result") or {}
                    data = (result.get("structuredContent") or {}).get("data") or {}
                    if result.get("isError") or not data.get("claimUrl"):
                        text = json.dumps(answer, ensure_ascii=False)[:300]
                        entry.update({"status": "refused", "note": text, "at": now()})
                        save_ledger(ledger)
                        print(product["id"], "STOPPED: create refused:", text, flush=True)
                        break
                    entry.update({
                        "product_id": data["id"],
                        "claim_url": data["claimUrl"],
                        "claim_expires": data.get("expiresAt"),
                        "status": "created",
                        "approved": approved,
                        "at": now(),
                    })
                    entry.pop("note", None)
                    save_ledger(ledger)
                if entry.get("claim_url"):
                    claim_in_browser(page, entry)
                    save_ledger(ledger)
                join_queue(page, entry)
                save_ledger(ledger)
                done_this_run += 1
                print(product["id"], "in free queue, position", entry["queue_position"], "|", entry.get("estimate"), flush=True)
            except Exception as error:
                save_ledger(ledger)
                print(product["id"], "STOPPED:", str(error).splitlines()[0][:200], flush=True)
                break
    left = [product["id"] for product in load(PRODUCTS)["products"] if store.get(product["id"], {}).get("status") not in ("in free queue", "skipped")]
    print(f"queued this run: {done_this_run} | still not in the queue: {len(left)}", flush=True)
    return 0


def status():
    store = load(LEDGER).get("peerpush", {})
    products = load(PRODUCTS)["products"]
    for product in products:
        entry = store.get(product["id"], {})
        print(product["id"], "|", entry.get("status", "not started"), "|", entry.get("queue_position", ""), "|", entry.get("estimate", "") or "")
    queued = sum(1 for product in products if store.get(product["id"], {}).get("status") == "in free queue")
    print(f"{queued} of {len(products)} in the free queue")
    return 0


def main(argv):
    if argv and argv[0] == "book" and len(argv) > 1:
        approved = argv[argv.index("--approved") + 1] if "--approved" in argv else ""
        limit = int(argv[argv.index("--max") + 1]) if "--max" in argv else PER_RUN
        only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
        return book(argv[1], approved, limit, only)
    if argv and argv[0] == "status":
        return status()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
