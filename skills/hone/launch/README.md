# /hone launch: put products on Product Hunt and similar marketplaces

`/hone launch [all | <project>]`, "put my projects on Product Hunt", "launch it", "list it on the launch sites".
Grow (`grow/README.md`) promotes one project over time; launch is the one-time listing of each product on the
launch marketplaces. `mandate.md` wins every conflict.

`T` = `PY ~/.vector/skills/hone/launch/tools/`. Set `HTTPS_PROXY` first (see `lessons.md`).

## Files

| File | What it holds |
|---|---|
| `products.json` | every product that may be launched (name, link, tagline of 60 characters or less, text, first comment, topics, day), plus `held` and `excluded` with the reason |
| `marketplaces.json` | every marketplace checked: cost, sign-in, its own rule, cap per day, status, date checked |
| `ledger.json` | what was sent where (ids, dates, his words of approval). Never a token |
| `tools/assets.py` | 240x240 logo + 1270x760 screenshot per product |
| `tools/ph_mcp.py` | client for Product Hunt's official MCP (`mcp.producthunt.com`) |
| `tools/ph_launch.py` | `draft`, `preview`, `table`, `submit ID --approved "..."`, `continue`, `status` |
| `tools/continue_daily.py` | the daily task: runs `ph_launch.py continue`, then `peerpush_web.py book` (2 a day), logs to `continue.log`, removes itself when both are done |
| `../statusbot/` | Telegram status bot: `collect.py` uploads the state of every project (hourly, and at the end of the daily task); see `statusbot/README.md` |
| `tools/tinylaunch.py` | `dates`, `plan` (public API). `send` needs his e-mail code; not used |
| `tools/tinylaunch_web.py` | `book ASSETS_DIR --approved "..."`, `status`: the web form in the automation browser (free launch only) |
| `tools/peerpush_web.py` | `book ASSETS_DIR --approved "..."`, `status`: PeerPush's MCP create, then claim + free queue in the automation browser; 2 a day |
| `logos.json` | public logo address per product, for sites that want a logo URL (PeerPush) |
| `tools/kit.py` | paste kit for the sites that need Juwen himself |

## Steps

1. **Inventory.** `gh repo list juw12` + the portfolio catalog. `all` = every public product; `<project>` = that one.
2. **Eligibility.** A product goes in only if a stranger can use it today from a live public page. Out, with the
   reason written in `products.json`: content, reports and lists; other people's products; company-related work;
   previews that are not usable yet; anything that uses someone else's IP or breaks a third party's terms; a second
   listing for the same idea. Hold (do not send, say why): pages that are not in English, and anything that acts
   on other networks for the user until those networks' rules are checked.
3. **Copy.** Tagline of 60 characters or less, short text of 500 or less, first comment. Every claim is checked
   against the live page or the repo, not memory. No superlatives, no invented numbers, no personal stories he
   did not tell. The first comment says an AI helped draft it.
4. **Assets.** `T assets.py OUT_DIR [--only ids]`. Look at the contact sheet before using them.
5. **Product Hunt.** `T ph_launch.py draft ASSETS_DIR`, then `preview`, then `table OUT.md`. A draft is private.
   The preview lists what a submit would do (public launch on its day, his upvote, product page, maker, pinned
   first comment). Show him the table. Only after his yes: `T ph_launch.py submit ID --approved "<his words>"`
   for one, or `T ph_launch.py continue --approved "<his words>"` for all. `continue` stores his words in the
   ledger, sends every dated draft, stops at the first refusal, and is safe to run again (see Daily task).
6. **Other marketplaces.** Read `marketplaces.json`; re-check any row older than 30 days. Use a site only by its
   official route for assistants or by a sign-in he already has in the automation browser. TinyLaunch:
   `T tinylaunch.py plan OUT.md`, then his go and his choice of free, then
   `T tinylaunch_web.py book ASSETS_DIR --approved "<his words>"` (creates each startup and books the free
   Monday in `tinylaunch_date`; continues a half-made one instead of making a second). PeerPush, once he is
   signed in there: `T peerpush_web.py book ASSETS_DIR --approved "<his words>"` (their MCP makes a private
   draft, the browser claims it and joins the free queue; 2 a day, never a paid button). Read each site's
   terms before the first submit: Uneed forbids automated use, so it stays his by hand; LaunchIgniter and
   Fazier want their badge on the product site, which is his decision. Everything else that
   needs his sign-in, his e-mail or a human check goes in the kit: `T kit.py OUT.md ASSETS_DIR`.
7. **Records.** Ledger, run log with `Assumed:` lines, Cairn todos for each thing that waits on him, dated `Next:`.

## Rules

- **His yes before anything public.** Product Hunt's own tool text and TinyLaunch's agent guide both ask for the
  user's confirmation of a final summary. A preview is not an approval. Tokens are never stored.
- **Calendar.** Product Hunt: one launch a day at most (they allow two), games on weekends, no launch on public
  holidays. They take a day only up to about a month ahead (`get_launch_context` names the range); a draft
  past that has no day, and a submit without a day makes a product page that is not public. Give it a day
  with `update_launch` when the range reaches it (`continue` does this once his yes covers every product).
  TinyLaunch: one product per Monday; the site refuses a second launch from one account on the same date, and
  free places start about a month out. Other sites: the cap in `marketplaces.json`.
- **One listing per product per site.** Check `ledger.json` first; never re-send, never relaunch without a major
  update.
- **Free only.** No paid tier, no ads tools or scopes, no "skip the queue".
- **Not his to give away without his word:** his e-mail address, a badge on his sites, a new account with a
  password, his signature.
- **No human-check solving.** A check that passes by itself is fine; a question or puzzle is his.
- **No asking for upvotes**, no vote rings, no fake comments. The only vote is his own, which Product Hunt adds.
- **Say what is true.** A draft is a draft, a place in a queue is a place in a queue. Report dates, not reach.
- A launch a day for weeks gets little attention each. Say so, and offer weekly or a shorter list.

## Daily task

Product Hunt opens one more day each day, so a long list cannot all be dated at once. When his yes covers
every product ("keep automation adding until all done"), register the Windows task once:

```
Register-ScheduledTask -TaskName hone-launch-continue -Trigger (New-ScheduledTaskTrigger -Daily -At 09:10)
  -Action (New-ScheduledTaskAction -Execute pythonw.exe -Argument '"...\launch\tools\continue_daily.py"')
  -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable)
```

- Each run gives the next undated draft the next free day (holidays skipped), submits it with the stored
  approval, and appends one line per product to `launch/continue.log`. A missed day is caught up on the next run.
- It uses the local proxy when it is running and goes direct when it is not.
- Then it puts the next 2 products in PeerPush's free queue. It starts the automation browser from
  `ledger.json` > `automation` > `browser` when that is closed; a lost sign-in stops it with a Cairn todo.
- A refusal stops that site's step and adds a Cairn todo (once, not every day). When every product is
  scheduled on Product Hunt and queued on PeerPush the task deletes itself.
- Last, it runs `statusbot/collect.py`, so the Telegram status bot shows the new state right after the run (one `status bot:` line in the log).
- Check: `T continue_daily.py --dry`. Stop: `schtasks /Delete /TN hone-launch-continue /F`.
- Registered 2026-12-03 for the 14 drafts that wait for 5 to 18 Jan 2027, and for the 36 PeerPush entries (about 18 days).

## Stop line

First run: `Stopped: needs you for your yes on the launch previews.` Give him the table, the calendar, what was
held or left out and why, and the exact words to reply with ("yes", or the ones to drop or move). After his
yes: send, verify from the service itself (`list_my_launches`, the TinyLaunch success page), and stop on the one
thing only he can do, such as a Google sign-in in the automation browser window. For that sign-in: open the
site's Google page in a new window with only his e-mail filled in and wait; he types the password or passkey.

## What stays on one computer

`products.json`, `ledger.json` and `continue.log` are the user's own data and are not in this repository
(`.gitignore`). The ledger is the only record of what was already sent: run launch from the computer that
holds it, or carry the ledger there first, or a product is listed twice. `../statusbot/` and `lessons.md` are
each computer's own too; the daily task skips the status bot when it is absent. The contact address PeerPush
may show is read from `~/.config/hone-grow/contact.txt`, beside the Product Hunt sign-in.
