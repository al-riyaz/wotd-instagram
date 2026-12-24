# Automated Instagram token renewal (no keys exposed)

Instagram long-lived tokens expire in ~60 days. This project keeps the
token alive automatically and **never puts it in a GitHub secret or an
Actions log** — the live token lives in a *private Gist*, and only a
minimal Gist-editing key is stored in Actions.

## How it works

```
Daily job (6:30 PM IST):
   read token from private Gist  ->  post  ->  refresh token  ->  write new token back to Gist

Weekly job (Mon 06:00 UTC):
   read  ->  refresh  ->  write        (safety net if a daily run is skipped)
```

Each refresh returns a brand-new 60-day token, so as long as one job runs
inside any 60-day window, the token never lapses.

Result: the Instagram token is never a GitHub secret, never printed, never
in logs. The only Actions secrets are your app id/secret and a key that
can edit *one* Gist and nothing else.

---

## One-time setup

### Step 1 — Create the private Gist that holds the token
1. Go to https://gist.github.com.
2. Filename: `token.json`
3. Content — paste your current long-lived Instagram token
   (from SETUP_KEYS.md step 3c):
   ```json
   {"access_token": "PASTE_YOUR_LONG_LIVED_TOKEN_HERE", "refreshed_at": ""}
   ```
4. Click **Create secret gist** (secret = private/unlisted).
5. Copy the **Gist ID** from the URL:
   `https://gist.github.com/yourname/`**`abc123def456...`** ← that part.
   → this is `GIST_ID`.

### Step 2 — Create a fine-grained key that can edit ONLY Gists
1. Go to https://github.com/settings/personal-access-tokens/new
   (Settings → Developer settings → Fine-grained tokens → Generate new).
2. Name it e.g. `wotd-gist`, set an expiry (e.g. 1 year).
3. Under **Account permissions**, find **Gists** → set to
   **Read and write**. Grant nothing else.
4. Generate and copy the token (starts `github_pat_...`).
   → this is `GIST_TOKEN`.

   This key can touch your Gists and literally nothing else — not your
   repos, not other secrets.

### Step 3 — Get your Facebook App ID and Secret
These let the job call the refresh endpoint.
1. https://developers.facebook.com → your app → **Settings → Basic**.
2. Copy **App ID** → `FB_APP_ID`.
3. Click **Show** next to **App Secret**, copy it → `FB_APP_SECRET`.

### Step 4 — Add the secrets to GitHub
Repo → **Settings → Secrets and variables → Actions → New repository
secret**. You should now have these (note: `IG_ACCESS_TOKEN` is GONE —
it's in the Gist now):

| Secret          | Value                                    |
|-----------------|------------------------------------------|
| `GEMINI_API_KEY`| Google Gemini key                        |
| `IG_USER_ID`    | Instagram business account id            |
| `GIST_ID`       | the token Gist's id                      |
| `GIST_TOKEN`    | fine-grained PAT (Gists read/write only) |
| `FB_APP_ID`     | Facebook App ID                          |
| `FB_APP_SECRET` | Facebook App Secret                      |

### Step 5 — Test the renewal on its own first
Actions → **Weekly Token Refresh → Run workflow**. It should log
`token refreshed and stored` (or `token unchanged` if the token is under
24h old — Instagram won't refresh a token that new; that's expected).
Then open your Gist and confirm `refreshed_at` updated.

Then test the full post: Actions → **Daily Tamil Word of the Day →
Run workflow**.

---

## Security summary
- Instagram token: only ever in the **private Gist**, never in Actions.
- `GIST_TOKEN`: scoped to **Gists only** — worst case, it can edit your
  gists, nothing else. Rotate it from the same settings page anytime.
- Nothing is echoed to logs (the refresh function prints status, not the
  token value).

---

## Recommended: a system user token (not tied to your Facebook login)

A normal token is cancelled whenever you change your Facebook password or
Facebook runs a security check. A **system user** token belongs to your
Meta Business account instead, and can be set to never expire.

1. Go to https://business.facebook.com/settings and check that the
   Facebook Page, the Instagram account and the app from `FB_APP_ID` are
   all in this business.
2. **Users → System users → Add**.
3. **Assign assets**: the Page (full control), the Instagram account and
   the app (Manage app).
4. **Generate token** → pick the same app → expiry **Never** → tick
   `instagram_basic`, `instagram_content_publish`, `pages_show_list`,
   `pages_read_engagement`, `pages_manage_posts`, `business_management`.
5. Paste it as `access_token` in the Gist's `token.json`. Leave
   `threads_token.json` alone; Threads has its own token.
6. Actions → **Weekly Token Refresh → Run workflow**. It should log
   `SYSTEM_USER token never expires — no refresh needed`.
