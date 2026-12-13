"""Upload the daily Short to YouTube and add it to a playlist.

Auth: a long-lived OAuth REFRESH token (from setup_youtube_token.py) is
exchanged for a 1-hour access token on every run, so nothing expires as
long as the Google OAuth consent screen is set to "In production".

Secrets:
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN  - OAuth client + token
  YT_PLAYLIST_ID     - playlist id to add each Short to (optional), or
  YT_PLAYLIST_NAME   - playlist title; found or created (public) on first run.
                       Default "Tamil Word of the Day".
  YT_PRIVACY         - public | unlisted | private (default public)

NOTE: until your Google Cloud project passes YouTube's API compliance
audit, YouTube locks every API upload to PRIVATE regardless of
YT_PRIVACY. See SETUP_YOUTUBE_LINKEDIN.md.
"""
import json
import os
import time

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
API = "https://www.googleapis.com/youtube/v3"


def _access_token():
    r = requests.post(TOKEN_URL, data={
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(
            f"YouTube token refresh failed ({r.status_code}): {r.text[:200]}. "
            "If it says invalid_grant, the refresh token expired — usually "
            "because the OAuth consent screen is still in 'Testing' mode. "
            "Publish the app and re-run setup_youtube_token.py."
        )
    return r.json()["access_token"]


def _playlist_by_name(auth):
    """Find the playlist titled YT_PLAYLIST_NAME on the channel, creating
    it (public) the first time."""
    name = os.environ.get("YT_PLAYLIST_NAME") or "Tamil Word of the Day"
    page = None
    while True:
        params = {"part": "snippet", "mine": "true", "maxResults": 50}
        if page:
            params["pageToken"] = page
        r = requests.get(f"{API}/playlists", params=params, headers=auth, timeout=30)
        r.raise_for_status()
        data = r.json()
        for p in data.get("items", []):
            if p["snippet"]["title"].strip().lower() == name.lower():
                return p["id"]
        page = data.get("nextPageToken")
        if not page:
            break
    r = requests.post(
        f"{API}/playlists", params={"part": "snippet,status"},
        headers={**auth, "Content-Type": "application/json"},
        json={"snippet": {"title": name,
                          "description": "A new English word every day, explained in Tamil."},
              "status": {"privacyStatus": "public"}},
        timeout=30,
    )
    r.raise_for_status()
    print(f"    created playlist '{name}'")
    return r.json()["id"]


def build_title(word_data, translation):
    word = word_data["word"].title()
    title = f"{word} in Tamil – {translation['word']} | Word of the Day #Shorts"
    return title[:100]  # YouTube title limit


def upload_short(video_path, title, description, tags=None):
    token = _access_token()
    auth = {"Authorization": f"Bearer {token}"}
    privacy = os.environ.get("YT_PRIVACY") or "public"

    meta = {
        "snippet": {
            "title": title,
            "description": (description + "\n\n#Shorts")[:5000],
            "tags": tags or ["word of the day", "tamil", "english vocabulary",
                             "learn english", "shorts"],
            "categoryId": "27",            # Education
            "defaultLanguage": "en",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    size = os.path.getsize(video_path)
    # 1) start a resumable session
    r = requests.post(
        UPLOAD_URL,
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={**auth, "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4",
                 "X-Upload-Content-Length": str(size)},
        data=json.dumps(meta), timeout=60,
    )
    if r.status_code != 200:
        raise RuntimeError(f"YouTube upload init failed ({r.status_code}): {r.text[:300]}")
    session = r.headers["Location"]

    # 2) send the bytes (small file: one shot, with a couple of retries)
    for attempt in range(3):
        with open(video_path, "rb") as f:
            r = requests.put(session, headers={**auth, "Content-Type": "video/mp4"},
                             data=f, timeout=300)
        if r.status_code in (200, 201):
            break
        if r.status_code in (500, 502, 503, 504) and attempt < 2:
            time.sleep(5 * (attempt + 1))
            continue
        raise RuntimeError(f"YouTube upload failed ({r.status_code}): {r.text[:300]}")

    video = r.json()
    video_id = video["id"]
    status = video.get("status", {})
    if privacy != "private" and status.get("privacyStatus") == "private":
        print("    ! YouTube kept the video PRIVATE — the API project hasn't "
              "passed YouTube's audit yet (see SETUP_YOUTUBE_LINKEDIN.md).")

    try:
        playlist = os.environ.get("YT_PLAYLIST_ID") or _playlist_by_name(auth)
    except Exception as e:
        playlist = None
        print(f"    ! could not find/create playlist: {e}")
    if playlist:
        r = requests.post(
            f"{API}/playlistItems", params={"part": "snippet"},
            headers={**auth, "Content-Type": "application/json"},
            json={"snippet": {"playlistId": playlist,
                              "resourceId": {"kind": "youtube#video",
                                             "videoId": video_id}}},
            timeout=60,
        )
        if r.status_code >= 400:
            # The upload itself worked, so report but don't fail.
            print(f"    ! could not add to playlist ({r.status_code}): {r.text[:200]}")
        else:
            print(f"    added to playlist {playlist}")

    return video_id
