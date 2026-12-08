"""TinyLaunch through its web form, in the automation browser that is already signed in.

    python tinylaunch_web.py book ASSETS_DIR --approved "his words" [--max N] [--only ID]
        for each product without a TinyLaunch launch: create the startup, then book the FREE weekly
        launch on its `tinylaunch_date` (products.json), or the next Monday that still has a free place.
    python tinylaunch_web.py status
        what the ledger holds.

Rules (/hone launch):
- Free launch only. The script clicks "Standard", feedback "None", "Schedule Free Launch" and
  "Continue with free launch", and stops if any of those is missing. It never clicks Premium.
- One product per Monday: the site refuses a second launch from one account on the same date
  ("You already scheduled a launch for this date"), so PER_WEEK is 1.
- One listing per product: a product with a launch id in the ledger is skipped; one with only a
  startup id continues at the date step instead of creating a second startup.
- Needs the automation Edge (CDP, default http://127.0.0.1:9474, env HONE_CDP) signed in to TinyLaunch.
  It stops at the first product the site refuses and writes the reason to the ledger.
- Run for real on 2026-12-03 (Cairn first, then the rest).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PRODUCTS = ROOT / "products.json"
LEDGER = ROOT / "ledger.json"
CDP = os.environ.get("HONE_CDP", "http://127.0.0.1:9474")
BASE = "https://www.tinylaunch.com"
PER_WEEK = 1


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S+07:00")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_ledger(ledger):
    with open(LEDGER, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(ledger, indent=1, ensure_ascii=False) + "\n")


def paragraphs(item):
    parts = [item["description"], item["why"], (item.get("limits", "") + " " + item.get("try_it", "")).strip()]
    if item.get("open_source"):
        parts.append("Source code: https://github.com/juw12/" + item["repo"])
    return [part for part in parts if part]


def label(date):
    return date.strftime("%a, %b ") + str(date.day)


def booked_per_day(ledger):
    counts = {}
    for entry in ledger.get("tinylaunch", {}).values():
        if entry.get("launch_id"):
            counts[entry["date"]] = counts.get(entry["date"], 0) + 1
    return counts


def create_startup(page, item, assets):
    page.goto(BASE + "/dashboard/startups/new", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_selector("#name")
    page.wait_for_timeout(1500)
    page.fill("#name", item["name"])
    page.fill("#tagline", item["tagline"])
    files = page.locator("input[type=file]")
    files.nth(0).set_input_files(str(assets / item["id"] / "thumb.png"))
    page.wait_for_timeout(1500)
    files = page.locator("input[type=file]")
    files.nth(files.count() - 1).set_input_files(str(assets / item["id"] / "shot.png"))
    page.wait_for_timeout(1500)
    page.fill("#url", item["url"])
    page.locator("[contenteditable=true]").first.click()
    for index, paragraph in enumerate(paragraphs(item)):
        if index:
            page.keyboard.press("Enter")
        page.keyboard.insert_text(paragraph)
    page.select_option("#category", label=item["tinylaunch_category"])
    page.check("#terms")
    page.wait_for_timeout(500)
    page.get_by_role("button", name="Create Startup").click()
    try:
        page.wait_for_url(re.compile(r"/dashboard/startups/\d+/launch"), timeout=60000)
    except Exception:
        body = page.inner_text("body")
        problems = [line.strip() for line in body.splitlines() if re.search(r"(?i)error|already|invalid|required|limit|failed|too ", line)]
        raise RuntimeError("startup was not created: " + " / ".join(problems[:5])[:400])
    return int(re.search(r"/startups/(\d+)/launch", page.url).group(1))


def day_labels(page):
    return page.evaluate(
        "() => [...document.querySelectorAll('main button')].map(n => n.innerText.replace(/\\s+/g, ' ')).filter(t => /^Mon, /.test(t))")


def find_day(page, date):
    """The date button for `date`, turning pages when needed. None when the day is not offered."""
    for _ in range(12):
        page.wait_for_selector("button:has-text('Mon, ')", timeout=30000)
        button = page.locator("button", has=page.get_by_text(label(date), exact=True))
        if button.count():
            return button.first
        following = page.get_by_role("button", name="Next Page")
        if not following.count() or following.first.is_disabled():
            return None
        before = day_labels(page)
        following.first.click()
        for _ in range(40):  # the next page loads after the click; wait until the days really changed
            page.wait_for_timeout(500)
            if day_labels(page) != before:
                break
        else:
            return None
    return None


def book_free(page, startup_id, date, taken):
    """Book the free launch on `date` or the next Monday with a free place. Returns (launch_id, date)."""
    for _ in range(30):
        if taken.get(date.isoformat(), 0) >= PER_WEEK:
            date += datetime.timedelta(days=7)
            continue
        page.goto(f"{BASE}/dashboard/startups/{startup_id}/launch", wait_until="domcontentloaded", timeout=60000)
        button = find_day(page, date)
        if button is None:
            raise RuntimeError(f"{date} is not offered yet")
        if "Free available" not in button.inner_text():
            date += datetime.timedelta(days=7)
            continue
        button.click()
        dialog = page.locator("[role=dialog]").first
        dialog.wait_for(timeout=20000)
        title = dialog.inner_text().splitlines()[0]
        expected = date.strftime("%B ") + str(date.day)
        if expected not in title:
            raise RuntimeError(f"dialog is for '{title}', wanted {expected}")
        dialog.locator("button", has=page.get_by_text("Standard", exact=True)).first.click()
        page.wait_for_timeout(800)
        dialog.locator("label", has=page.locator("input[type=radio][value=none]")).first.click()
        page.wait_for_timeout(800)
        confirm = dialog.get_by_role("button", name="Schedule Free Launch", exact=True)
        if not confirm.count():
            raise RuntimeError("no 'Schedule Free Launch' button; nothing booked")
        confirm.click()
        upsell = page.get_by_role("button", name="Continue with free launch")
        try:
            upsell.first.wait_for(state="visible", timeout=15000)
        except Exception:
            pass  # no upsell dialog this time
        try:
            with page.expect_response(
                    lambda response: response.request.method == "POST" and response.url.endswith(f"/startups/{startup_id}/launch"),
                    timeout=45000) as answer:
                if upsell.count():
                    upsell.first.click()
            reply = answer.value.text()
        except Exception:
            reply = ""
        refused = re.search(r'"success":false,"message":"([^"]*)"', reply)
        if refused:
            if "already scheduled a launch for this date" in refused.group(1):
                taken[date.isoformat()] = PER_WEEK
                date += datetime.timedelta(days=7)
                continue
            raise RuntimeError("site refused: " + refused.group(1))
        page.wait_for_url(re.compile(r"/dashboard/launches/\d+/success"), timeout=60000)
        return int(re.search(r"/launches/(\d+)/success", page.url).group(1)), date
    raise RuntimeError("no free Monday found in 30 weeks")


def book(assets, approved, limit, only):
    from playwright.sync_api import sync_playwright

    products = load(PRODUCTS)["products"]
    products.sort(key=lambda item: item.get("tinylaunch_date", "9999"))
    ledger = load(LEDGER)
    entries = ledger.setdefault("tinylaunch", {})
    done = 0
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(CDP)
        page = browser.contexts[0].pages[0]
        page.set_default_timeout(30000)
        for item in products:
            pid = item["id"]
            if only and pid != only:
                continue
            entry = entries.setdefault(pid, {})
            if entry.get("launch_id"):
                continue
            if item.get("status") != "eligible" or not item.get("tinylaunch_date"):
                continue
            if limit is not None and done >= limit:
                break
            try:
                if not entry.get("startup_id"):
                    entry["startup_id"] = create_startup(page, item, assets)
                    entry["status"] = "startup created, no launch yet"
                    entry["created_at"] = now()
                    save_ledger(ledger)
                wanted = datetime.date.fromisoformat(item["tinylaunch_date"])
                launch_id, date = book_free(page, entry["startup_id"], wanted, booked_per_day(ledger))
            except Exception as error:
                entry["error"] = str(error).splitlines()[0][:400]
                entry["error_at"] = now()
                save_ledger(ledger)
                print(pid, "STOPPED:", entry["error"], flush=True)
                return 1
            entry.pop("error", None)
            entry.pop("error_at", None)
            entry.update({
                "launch_id": launch_id,
                "date": date.isoformat(),
                "type": "free",
                "status": "scheduled, pending review",
                "url": f"{BASE}/dashboard/launches/{launch_id}/success",
                "approved": approved,
                "at": now(),
            })
            save_ledger(ledger)
            done += 1
            print(pid, date.isoformat(), "scheduled", "startup", entry["startup_id"], "launch", launch_id, flush=True)
            page.wait_for_timeout(4000)
    left = [item["id"] for item in products if not entries.get(item["id"], {}).get("launch_id") and item.get("status") == "eligible"]
    print("booked this run:", done, "| still without a launch:", len(left), flush=True)
    return 0


def status():
    ledger = load(LEDGER)
    entries = ledger.get("tinylaunch", {})
    for pid, entry in sorted(entries.items(), key=lambda pair: pair[1].get("date", "9999")):
        print(pid, entry.get("date", "-"), entry.get("status", "-"), entry.get("launch_id", "-"), entry.get("error", ""))
    print(sum(1 for entry in entries.values() if entry.get("launch_id")), "launches booked")
    return 0


def main(argv):
    if len(argv) >= 2 and argv[1] == "status":
        return status()
    if len(argv) >= 3 and argv[1] == "book":
        if "--approved" not in argv:
            print("refused: book needs --approved \"his words\"")
            return 2
        approved = argv[argv.index("--approved") + 1]
        limit = int(argv[argv.index("--max") + 1]) if "--max" in argv else None
        only = argv[argv.index("--only") + 1] if "--only" in argv else None
        return book(Path(argv[2]), approved, limit, only)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
