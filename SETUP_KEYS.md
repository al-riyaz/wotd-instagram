# How to get the four keys

You need four secrets. Get all four, then add them to your GitHub repo
(last section). Budget ~30–45 min the first time — the Instagram one has
the most steps.

---

## 1. GEMINI_API_KEY (Google Gemini — for translation)

1. Go to https://aistudio.google.com/apikey and sign in with your Google
   account.
2. Click **Create API key** (you can create it in a new or existing
   Google Cloud project — a new one is fine).
3. Copy the key. Store it somewhere safe now.
4. Gemini has a **free tier** with daily limits that easily cover one
   translation a day, so you likely won't pay anything. Billing only
   matters if you exceed the free quota.

→ value for secret `GEMINI_API_KEY`

The model defaults to `gemini-flash-latest` (tracks the newest stable
Flash model). To pin a specific one, add an optional `GEMINI_MODEL`
secret, e.g. `gemini-2.5-flash`.

---


## 2 & 3. Instagram (IG_USER_ID + IG_ACCESS_TOKEN)

This is the involved one. Instagram only allows API posting from a
**Business or Creator** account that is linked to a **Facebook Page**.

### 3a. Prepare the account
1. In the Instagram app: **Settings → Account type and tools → Switch to
   professional account** → choose **Business** (or Creator).
2. Create a Facebook Page (facebook.com/pages/create) if you don't have
   one.
3. Link them: on the Facebook Page → **Settings → Linked accounts →
   Instagram** → connect.

### 3b. Create a Meta developer app
1. Go to https://developers.facebook.com, log in, and register as a
   developer (one-time).
2. **My Apps → Create App → Business** → give it a name.
3. In the app dashboard, add the **Instagram Graph API** product.

### 3c. Get a token + your IG user ID (quickest route)
1. Open the **Graph API Explorer**:
   https://developers.facebook.com/tools/explorer
2. Pick your app in the top-right dropdown.
3. Click **Generate Access Token** and grant these permissions:
   - `instagram_basic`
   - `instagram_content_publish`
   - `pages_show_list`
   - `pages_read_engagement`
   - `pages_manage_posts`   ← needed to post to the Facebook Page
   - `business_management`
4. This gives a **short-lived** token (~1 hour). Use it to find your IG
   user ID, then exchange it for a long-lived one (below).

**Find your Instagram user ID** — in the Explorer, run these GET calls:
```
me/accounts                     → note your Page's "id"  (= FB_PAGE_ID)
{page-id}?fields=instagram_business_account
```
The Page's `id` from `me/accounts` is your **FB_PAGE_ID** (for Facebook
posting). The `instagram_business_account.id` value is your **IG_USER_ID**.

**Exchange for a long-lived token (~60 days)** — paste this URL in a
browser, filling in the three blanks (App ID and App Secret are under
App Settings → Basic):
```
https://graph.facebook.com/v21.0/oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=SHORT_LIVED_TOKEN
```
The `access_token` it returns is your **IG_ACCESS_TOKEN**.

→ `IG_USER_ID`     = the instagram_business_account id
→ long-lived token = you'll put this in a private Gist, NOT a GitHub
  secret. See SETUP_TOKEN_RENEWAL.md — it auto-renews so it never expires.

> ⚠️ Long-lived tokens still expire in ~60 days. Set a calendar reminder
> to regenerate, or ask me to add an auto-refresh step.

> ⚠️ New Meta apps start in **Development mode**, which works fine while
> you (the app owner/admin) are the one posting. You only need App Review
> if other people's accounts will use it — not required here.

---

## Add all four to GitHub

1. Push this project to a GitHub repo (public = unlimited free Actions).
2. Repo → **Settings → Secrets and variables → Actions → New repository
   secret**.
3. Add each one, name exactly as below (case-sensitive):

   | Secret name        | Value                          |
   |--------------------|--------------------------------|
   | `GEMINI_API_KEY`   | Google Gemini key              |
   | `IG_USER_ID`       | Instagram business account id  |
   | `FB_PAGE_ID`       | Facebook Page id (from me/accounts) |
   | `IMGBB_API_KEY`    | free image host key (for IG)   |

   The Instagram **token** is NOT a secret — it lives in a private
   Gist and auto-renews. Follow **SETUP_TOKEN_RENEWAL.md** to set up
   the Gist plus these extra secrets: `GIST_ID`, `GIST_TOKEN`,
   `FB_APP_ID`, `FB_APP_SECRET`.

4. Test now: **Actions → Daily Tamil Word of the Day → Run workflow**.
   Check the log — it prints each of the four steps. If it posts, you're
   done; it'll then run itself every day at 6:30 PM IST.

---

## Note on the imgbb image host

Instagram's API can only post an image that's already at a public URL, so
the pipeline uploads the rendered PNG to **imgbb** (free, get a key at
https://api.imgbb.com) and hands Instagram that link. Facebook doesn't
need this — it accepts the image bytes directly.

If you'd rather use AWS S3 for hosting (given your setup), that's an easy
swap in `publisher._host_image`.

---

## Troubleshooting: Facebook post fails with 400 Bad Request

Instagram succeeding while Facebook returns `400` almost always means one
of three things (a 400 is permanent — retrying won't help; fix the cause):

1. **Token missing a scope.** The token needs `pages_show_list` AND
   `pages_manage_posts`. Regenerate it in Graph API Explorer with those
   ticked, then update the Gist (`token.json`).
2. **Wrong `FB_PAGE_ID`.** It must be the Page's id from `me/accounts`,
   not your personal profile id or the app id.
3. **Not a Page admin.** You must have an admin/content role on the Page.

Run the built-in diagnostic to see exactly which one it is:
```
export GIST_ID=...  GIST_TOKEN=...  FB_PAGE_ID=...
python debug_facebook.py
```
It prints your token's granted permissions, the Pages you administer with
their ids, and whether FB_PAGE_ID matches one. Fix whatever it flags.

## Retry behavior

The publisher retries **transient** errors (429 rate limit, 500/502/503/504)
up to 3 times with backoff. **Permanent** errors (like the 400 above) are
NOT retried — they surface immediately with Facebook's own error message so
you can fix the real cause.
