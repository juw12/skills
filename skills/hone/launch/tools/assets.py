"""Make the launch images for every product in products.json.

    python assets.py OUT_DIR [--only id,id] [--proxy http://host:port]

Per product it writes OUT_DIR/<id>/thumb.png (240x240, from the site's own icon; a lettermark only when
the site has no usable icon, and then meta.json says so) and OUT_DIR/<id>/shot.png (1270x760 screenshot of
the live page in a fresh headless Edge, never the signed-in browser). Results go to OUT_DIR/<id>/meta.json.
"""
from __future__ import annotations

import io
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PRODUCTS = HERE.parent / "products.json"
USER_AGENT = "Mozilla/5.0 (hone-launch assets; github.com/juw12)"


def fetch(url, proxy, timeout=30):
    handlers = [urllib.request.ProxyHandler({"https": proxy, "http": proxy})] if proxy else []
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener.open(request, timeout=timeout) as response:
        return response.read()


def icon_candidates(product, proxy):
    urls = []
    if product.get("icon"):
        urls.append(product["icon"])
    try:
        page_html = fetch(product["url"], proxy).decode("utf-8", "replace")
    except Exception:
        page_html = ""
    links = re.findall(r"<link[^>]+>", page_html, re.I)
    ranked = []
    for link in links:
        rel = re.search(r'rel=["\']([^"\']+)', link, re.I)
        href = re.search(r'href=["\']([^"\']+)', link, re.I)
        if not rel or not href or href.group(1).startswith("data:"):
            continue
        kind = rel.group(1).lower()
        if "apple-touch-icon" in kind:
            ranked.append((0, href.group(1)))
        elif "icon" in kind and not href.group(1).lower().endswith(".svg"):
            ranked.append((1, href.group(1)))
    urls += [urllib.parse.urljoin(product["url"], href) for _, href in sorted(ranked)]
    manifest = re.search(r'<link[^>]+rel=["\']manifest["\'][^>]*href=["\']([^"\']+)', page_html, re.I)
    if manifest:
        try:
            manifest_url = urllib.parse.urljoin(product["url"], manifest.group(1))
            icons = json.loads(fetch(manifest_url, proxy).decode("utf-8", "replace")).get("icons", [])
            icons.sort(key=lambda icon: -int(str(icon.get("sizes", "0x0")).split("x")[0] or 0))
            urls += [urllib.parse.urljoin(manifest_url, icon["src"]) for icon in icons if not icon.get("src", "").endswith(".svg")]
        except Exception:
            pass
    return urls


def lettermark(name):
    image = Image.new("RGB", (240, 240), (24, 28, 36))
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("segoeuib.ttf", 130)
    except OSError:
        font = ImageFont.load_default()
    letter = name.strip()[0].upper()
    box = draw.textbbox((0, 0), letter, font=font)
    draw.text(((240 - (box[2] - box[0])) / 2 - box[0], (240 - (box[3] - box[1])) / 2 - box[1]), letter, font=font, fill=(240, 240, 240))
    return image


def make_thumb(product, folder, proxy):
    for url in icon_candidates(product, proxy):
        try:
            image = Image.open(io.BytesIO(fetch(url, proxy))).convert("RGBA")
        except Exception:
            continue
        if min(image.size) < 120:
            continue
        side = min(image.size)
        left, top = (image.width - side) // 2, (image.height - side) // 2
        image = image.crop((left, top, left + side, top + side)).resize((240, 240), Image.LANCZOS)
        background = Image.new("RGBA", (240, 240), (255, 255, 255, 255))
        background.alpha_composite(image)
        background.convert("RGB").save(folder / "thumb.png")
        return {"thumb": "site icon", "thumb_source": url}
    lettermark(product["name"]).save(folder / "thumb.png")
    return {"thumb": "lettermark (the site has no usable icon)", "thumb_source": None}


def main(argv):
    out_dir = Path(argv[0])
    only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
    proxy = argv[argv.index("--proxy") + 1] if "--proxy" in argv else ""
    products = json.loads(PRODUCTS.read_text(encoding="utf-8"))["products"]
    products = [product for product in products if not only or product["id"] in only]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True, proxy={"server": proxy} if proxy else None)
        for product in products:
            folder = out_dir / product["id"]
            folder.mkdir(parents=True, exist_ok=True)
            meta = {"id": product["id"], "url": product["url"]}
            try:
                meta.update(make_thumb(product, folder, proxy))
            except Exception as error:
                meta["thumb_error"] = str(error)[:200]
            try:
                context = browser.new_context(viewport={"width": 1270, "height": 760}, device_scale_factor=1)
                page = context.new_page()
                page.goto(product["url"], wait_until="load", timeout=45000)
                page.wait_for_timeout(3500)
                page.screenshot(path=str(folder / "shot.png"))
                meta["shot"] = "ok"
                meta["title"] = page.title()
                context.close()
            except Exception as error:
                meta["shot_error"] = str(error)[:200]
            (folder / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
            print(json.dumps(meta), flush=True)
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
