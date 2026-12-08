# Grow - promote, reach out, earn (`/hone grow <project>`)

Goal: real users and real money for a shipped project, measured honestly. Run it after the product passes a
/hone loop; growth multiplies quality, it does not replace it. Tools: `PY` = system Python 3.13,
`G` = `PY ~/.vector/skills/hone/grow/tools/kit.py`, `gh` (logged in as juw12).

## 0. Readiness gate (stop and fix if any fails)

- Works end to end for a stranger: live URL loads, install or demo works (checked, not assumed).
- Landing page live and honest (`/hone landing`); every claim traceable to the repo.
- A working way to get value back: price + checkout, sponsor/donate link, or "hire me" contact. Pick with the
  founder stages (`/founder-offer`, `/founder-pricing`, `/founder-cfo` in ambitious-founder). Accounts on
  payment platforms are Juwen's to create; if missing, queue it as his one action.
- A metric source: GitHub stars/traffic (`gh api repos/juw12/<repo>/traffic/views`), store or checkout
  dashboard, signup count. Record the baseline before any promotion.

## 1. Owned channels - autonomous (standing approval)

GitHub release with real notes, topics, social preview image, README hero + demo GIF + clear call to action,
`.github/FUNDING.yml` (only for accounts that exist), portfolio card, landing page, SEO title/description/
sitemap, Obsidian Update Log. Verify each live.

## 2. Find where the users already are

`web_search` 10-20 targets with a clear fit: curated awesome lists, relevant directories, communities and
subreddits that allow show-and-tell, newsletters that take submissions, people who publicly asked for this
kind of tool. For each, read and quote its self-promotion rule. Skip anywhere the rule forbids it.

## 3. Drafts and the outreach kit

One draft per target, written for that audience: what it does for them, "I built this", one link, no hype,
no invented numbers or testimonials. Put targets in `grow/out/<project>/targets.json`
(shape: `grow/targets.example.json`), then:

```
G grow/out/<project>/targets.json --out grow/out/<project>/kit.html
```

The kit is one page: copy buttons, prefilled submit links and mailto drafts, done-checkboxes. `G` refuses
drafts without the project link, without a fit reason or rule, or emails without a public business contact.

## 4. Send (standing approval 2026-11-07)

Juwen pre-approved GitHub-side outreach ("for what you won't do, you can do it", 2026-11-07). After `kit.py`
passes with 0 rejected drafts, open the curated-list PRs/issues, Discussions posts and releases with `gh` as
juw12, following each repo's CONTRIBUTING. Then report the links. Limits: at most 5 new PRs/issues a day, one per
repo, never re-open a closed or rejected one.

Outside GitHub (Reddit, X, LinkedIn, HN, newsletters, e-mail):
- Post through the official API only if Juwen set up his own tokens in `~/.config/hone-grow/` (never a work
  account, never his logged-in browser session).
- Otherwise hand over the kit: one tap per post from his account.
- Accounts, KYC, 2FA and payments need his identity: prepare everything up to his final click.

## 5. Reaching out to people

Only public business contacts with a clear reason (editors' submission address, maintainers who asked for
such a tool). Personal, short, one follow-up at most, an opt-out line, at most 10 a day, sent from his
account. Never scraped lists, bulk mail or cold DMs to random users.

## 6. Measure and repeat

After 7 days compare with the baseline: stars, views/clones, signups, sales. Log in
`grow/history/<project>.md` (channel | sent | result). Keep the channels that moved the metric, drop the rest,
queue the next round in the Precedent Queue. Report numbers as they are, including zero.

## Never

Fake reviews, stars, followers or upvotes; sockpuppets or astroturfing; buying engagement; posting where rules
forbid self-promotion; spam; misleading claims; impersonation; paying, signing up for accounts or sending
money without Juwen's yes. Not financial or legal advice.

## What stays on one computer

`grow/out/` (targets, kits) and `grow/history/` (what was sent, what it brought) are the user's own data and
are not in this repository (`.gitignore`).
