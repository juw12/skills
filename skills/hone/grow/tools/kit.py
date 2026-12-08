"""Outreach kit generator for /hone grow.

Usage: PY kit.py targets.json --out kit.html

Builds one offline HTML page with a card per target: fit reason, the target's self-promotion rule, the
draft with a copy button, an open/submit link (prefilled mailto for emails) and a done-checkbox that is
remembered in the browser. Refuses targets that break the grow rules instead of quietly including them.
Standard library only.
"""
import argparse
import html
import json
import sys
import urllib.parse

KINDS = {"list-pr", "community-post", "directory", "newsletter", "email", "dm"}
SELF_PROMO_KINDS = {"community-post", "newsletter", "email", "dm"}
MAX_DRAFT = {"list-pr": 300, "directory": 600, "community-post": 1500, "newsletter": 1200, "email": 1200, "dm": 600}


def validate(data):
    """Return (errors, warnings). Errors block the kit."""
    errors, warnings = [], []
    project_url = data.get("url", "").strip()
    if not project_url:
        errors.append("top-level 'url' (the project link) is required")
    seen = set()
    for index, target in enumerate(data.get("targets", []), 1):
        label = f"#{index} {target.get('name', '?')}"
        kind = target.get("kind")
        draft = target.get("draft", "")
        if kind not in KINDS:
            errors.append(f"{label}: kind must be one of {sorted(KINDS)}")
            continue
        for field in ("name", "url", "fit", "rule", "draft"):
            if not str(target.get(field, "")).strip():
                errors.append(f"{label}: '{field}' is required (no target without a fit reason and its rule)")
        if project_url and project_url not in draft:
            errors.append(f"{label}: draft must contain the project link {project_url}")
        if kind in SELF_PROMO_KINDS and "built" not in draft.lower() and "made" not in draft.lower():
            errors.append(f"{label}: self-promotion must disclose it is yours (e.g. 'I built ...')")
        if kind == "email" and not target.get("email"):
            errors.append(f"{label}: email needs a public business contact in 'email'")
        if len(draft) > MAX_DRAFT.get(kind, 1500):
            warnings.append(f"{label}: draft is {len(draft)} chars; keep {kind} under {MAX_DRAFT[kind]}")
        key = (target.get("url", "").lower(), kind)
        if key in seen:
            errors.append(f"{label}: duplicate target")
        seen.add(key)
    if not data.get("targets"):
        errors.append("no targets")
    return errors, warnings


def open_link(target):
    if target["kind"] == "email":
        query = urllib.parse.urlencode({"subject": target.get("subject", ""), "body": target["draft"]},
                                       quote_via=urllib.parse.quote)
        return f"mailto:{target['email']}?{query}", "Open email draft"
    return target.get("submit_url") or target["url"], "Open"


def render(data):
    project = html.escape(data.get("project", "project"))
    cards = []
    for index, target in enumerate(data["targets"]):
        link, link_label = open_link(target)
        cards.append(f"""
<section class="card" data-id="{index}">
  <label class="done"><input type="checkbox" data-id="{index}"> done</label>
  <h2>{html.escape(target['name'])} <span class="kind">{html.escape(target['kind'])}</span></h2>
  <p><b>Why it fits:</b> {html.escape(target['fit'])}</p>
  <p><b>Their rule:</b> {html.escape(target['rule'])}</p>
  {f"<p><b>Subject:</b> {html.escape(target['subject'])}</p>" if target.get('subject') else ""}
  <textarea id="d{index}" rows="5">{html.escape(target['draft'])}</textarea>
  <div class="actions">
    <button onclick="copyDraft({index})">Copy draft</button>
    <a class="button" href="{html.escape(link)}" target="_blank" rel="noopener">{link_label}</a>
    <a href="{html.escape(target['url'])}" target="_blank" rel="noopener">source</a>
  </div>
</section>""")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Outreach kit - {project}</title>
<style>
body {{ font: 15px/1.5 system-ui, sans-serif; max-width: 860px; margin: 2rem auto; padding: 0 1rem; color: #1b1b1b; }}
.card {{ border: 1px solid #ddd; border-radius: 10px; padding: 1rem 1.2rem; margin: 1rem 0; position: relative; }}
.card.is-done {{ opacity: .5; }}
.kind {{ font-size: .75rem; background: #eef; padding: .1rem .5rem; border-radius: 99px; vertical-align: middle; }}
.done {{ position: absolute; right: 1rem; top: 1rem; }}
textarea {{ width: 100%; font: inherit; padding: .5rem; box-sizing: border-box; }}
.actions {{ display: flex; gap: .6rem; align-items: center; margin-top: .5rem; }}
button, .button {{ background: #1b1b1b; color: #fff; border: 0; border-radius: 6px; padding: .45rem .9rem;
  font: inherit; cursor: pointer; text-decoration: none; }}
#progress {{ font-weight: 600; }}
</style></head><body>
<h1>Outreach kit - {project}</h1>
<p>Send from your own accounts. Each item follows the target's stated rule; edit any draft before sending.
<span id="progress"></span></p>
{''.join(cards)}
<script>
const key = "outreach-kit-{project}";
const state = JSON.parse(localStorage.getItem(key) || "{{}}");
function refresh() {{
  const boxes = document.querySelectorAll("input[type=checkbox]");
  let done = 0;
  boxes.forEach(box => {{
    box.checked = !!state[box.dataset.id];
    box.closest(".card").classList.toggle("is-done", box.checked);
    if (box.checked) done++;
  }});
  document.getElementById("progress").textContent = ` ${{done}} / ${{boxes.length}} done`;
}}
document.addEventListener("change", event => {{
  if (event.target.type !== "checkbox") return;
  state[event.target.dataset.id] = event.target.checked;
  localStorage.setItem(key, JSON.stringify(state));
  refresh();
}});
function copyDraft(index) {{
  navigator.clipboard.writeText(document.getElementById("d" + index).value);
}}
refresh();
</script></body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    try:
        with open(args.targets, encoding="utf-8-sig") as handle:  # -sig: tolerate BOMs from Windows editors
            data = json.load(handle)
    except (OSError, ValueError) as error:
        print(f"error: cannot read {args.targets}: {error}", file=sys.stderr)
        return 1
    errors, warnings = validate(data)
    for warning in warnings:
        print(f"warning: {warning}")
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        print("kit not written - fix the targets above", file=sys.stderr)
        return 1
    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render(data))
    print(f"kit written: {args.out} ({len(data['targets'])} targets)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
