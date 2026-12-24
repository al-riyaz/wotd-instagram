# Daily Tamil Word of the Day → Instagram + Facebook + Threads + YouTube Shorts

Scrapes the day's English Word of the Day, translates it to Tamil with
Gemini, renders a single 1080×1080 image, and posts it to **both
Instagram and a Facebook Page** — automatically at **6:30 PM IST** every
day, on free GitHub Actions.

## Pipeline
scrape → translate (Tamil) → render (HTML→PNG) → post to Instagram + Facebook Page
(+ Threads, a vertical YouTube Short added to a playlist —
both optional; see SETUP_YOUTUBE.md)

## Timing
Cron `0 13 * * *` = 13:00 UTC = 18:30 IST. GitHub can start a run hours
late or skip it, so there are two backup starts (9:07 PM and 11:41 PM IST).

**If a run is skipped or fails**, the next start posts only what is still
missing for that day's word, and stops if nothing is. Runs you start by
hand do the same. To pick places yourself, fill in **Post only to these**;
to repeat a post, tick **Post again**.

## Required secrets
Settings → Secrets and variables → Actions → New repository secret:
- `GEMINI_API_KEY`  — Google Gemini API key (translation)
- `IG_USER_ID`      — Instagram Business account ID
- `FB_PAGE_ID`      — Facebook Page ID (posts go here)
- `S3_BUCKET`       — private S3 bucket for hosting IG images
- `AWS_REGION`      — bucket region (e.g. ap-south-1)
- `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` — IAM user creds
- `GIST_ID`         — private Gist holding the auto-renewing token
- `GIST_TOKEN`      — fine-grained PAT, Gists read/write only
- `FB_APP_ID`       — Facebook App ID (for token refresh)
- `FB_APP_SECRET`   — Facebook App Secret (for token refresh)

The Meta token is NOT a secret — it lives in the private Gist and renews
automatically. See SETUP_KEYS.md for the base keys and
SETUP_TOKEN_RENEWAL.md for the token automation.

## Posting to both platforms
One token (with `instagram_content_publish` + `pages_manage_posts`) covers
both. Instagram posts via the image URL; Facebook uploads the image bytes
directly to the Page. If one platform fails, the other still posts; the run
only fails if BOTH fail.

## Test without waiting
Actions → Daily Tamil Word of the Day → Run workflow (the
`workflow_dispatch` button).

## Notes
- WhatsApp is intentionally not included: it has no public API to "post"
  to a feed/channel — only opt-in template messaging, which is a different
  product.

## Follow CTA / QR
Each post shows a "Follow @rya_riyaz" bar with your Instagram profile QR,
and the caption repeats the follow prompt. To change the handle or QR:
- Replace `assets/qr_source.png` with a new Instagram nametag QR.
- Update `HANDLE` in `renderer.py` and the handle in
  `publisher.build_caption`.
