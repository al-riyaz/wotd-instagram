# YouTube Shorts setup

Optional and switched off until configured. A failure here
never stops Instagram / Facebook / Threads from posting.

---

## YouTube Shorts (+ playlist)

Each day the square card becomes an ~11 s vertical 1080×1920 video
(slow push-in → fade to the follow card), uploaded with `#Shorts` in the
title and added to your playlist.

### Already have it from Monoloop?
The Monoloop repo uses the same secret names and its token already has
playlist access. Copy `YT_CLIENT_ID`, `YT_CLIENT_SECRET` and
`YT_REFRESH_TOKEN` from Monoloop's `secrets.properties` into this repo's
secrets and skip steps 1–2. The playlist "Tamil Word of the Day" is
created automatically (rename with the variable `YT_PLAYLIST_NAME`).

### 1. Google Cloud project
1. https://console.cloud.google.com → new project (e.g. `wotd-shorts`).
2. **APIs & Services → Library → YouTube Data API v3 → Enable.**
3. **OAuth consent screen** → External → fill app name + your email →
   add yourself as a test user → then click **PUBLISH APP** (status
   "In production"). *If you leave it in "Testing", the refresh token
   dies after 7 days.* You don't need Google verification for your own
   account — you'll just click through an "unverified app" warning once.
4. **Credentials → Create credentials → OAuth client ID → Desktop app.**
   Copy the Client ID and Client secret.

### 2. Get the refresh token (on your laptop, once)
```
pip install requests
python setup_youtube_token.py <CLIENT_ID> <CLIENT_SECRET>
```
Sign in with the Google account that owns the channel. It prints
`YT_REFRESH_TOKEN` and lists your playlists with their ids.
(Create the playlist on YouTube first if it doesn't exist.)

### 3. GitHub secrets
`YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
Playlist: auto-created by name (`YT_PLAYLIST_NAME` variable), or set `YT_PLAYLIST_ID`.
Optional repo **variable** `YT_PRIVACY` = `public` (default) / `unlisted` / `private`.

### 4. ⚠️ The audit — needed for PUBLIC videos
YouTube locks every video uploaded through the API by an **unaudited**
Google Cloud project to **private**, and those can't be appealed.
To make the Shorts public automatically, submit the
**YouTube API Services – Audit and Quota Extension Form**:
https://support.google.com/youtube/contact/yt_api_form
Describe it honestly: "personal script that uploads one educational
Tamil/English word-of-the-day Short per day to my own channel."
Until it's approved, either leave it running (Shorts land private and
are added to the playlist; flip them public by hand in Studio) or wait to
set `YT_REFRESH_TOKEN` until approval.

Quota: one upload/day is far under the default limits.


---

## Test
Actions → Daily Tamil Word of the Day → **Run workflow**.
The log shows `YouTube OK: https://youtube.com/shorts/…`.

Preview the Short locally: `python video.py assets/post.png assets/follow_card.jpg`
→ `short_preview.mp4`.
