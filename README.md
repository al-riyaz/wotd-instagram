# Daily Tamil Word of the Day → Instagram

Scrapes Merriam-Webster's Word of the Day, translates it to Tamil with an
LLM, renders a single 1080×1080 image, and posts it to Instagram —
automatically at **6:30 PM IST** every day, on free GitHub Actions.

## Pipeline
scrape → translate (Tamil) → render (HTML→PNG) → post single image

## Timing
Cron `0 13 * * *` = 13:00 UTC = 18:30 IST. GitHub's scheduler can run a
few minutes late under load — fine for a daily post.

## Required secrets
Settings → Secrets and variables → Actions → New repository secret:
- `GEMINI_API_KEY`  — Google Gemini API key (translation)
- `IG_USER_ID`      — Instagram Business account ID
- `IMGBB_API_KEY`   — free image host key
- `GIST_ID`         — private Gist holding the auto-renewing IG token
- `GIST_TOKEN`      — fine-grained PAT, Gists read/write only
- `FB_APP_ID`       — Facebook App ID (for token refresh)
- `FB_APP_SECRET`   — Facebook App Secret (for token refresh)

The Instagram token is NOT a secret — it lives in the private Gist and
renews automatically (~60-day tokens, refreshed daily + weekly). See
SETUP_KEYS.md for the base keys and SETUP_TOKEN_RENEWAL.md for the token
automation.

## Test without waiting
Actions → Daily Tamil Word of the Day → Run workflow (the
`workflow_dispatch` button).

## Notes
- Instagram long-lived tokens expire ~60 days — refresh before expiry.
- Scraping Merriam-Webster for republishing may conflict with their Terms
  of Use; their official Dictionary API is the clean alternative for a
  public/commercial account.

## Follow CTA / QR
Each post shows a "Follow @rya_riyaz" bar with your Instagram profile QR,
and the caption repeats the follow prompt. Note: Instagram feed posts
can't have a *tappable* follow button — the QR (scannable) and caption
mention are the standard way to drive follows.

To change the handle or QR:
- Replace `assets/qr_source.png` with a new Instagram nametag QR
  (Profile → menu → QR code → share/save).
- Update `HANDLE` in `renderer.py` and the handle in
  `publisher.build_caption`.
