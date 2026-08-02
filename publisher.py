"""Publish the daily word image to BOTH Instagram and a Facebook Page.

Both use Meta's Graph API and the same token family. The functions are
independent so a failure on one platform doesn't block the other.

Instagram (image post):
  needs the image at a PUBLIC URL, so we host it first, then:
  1. create media container (image_url + caption)
  2. publish the container

Facebook Page (photo post):
  can upload the image BYTES directly (no hosting needed):
  1. POST {page-id}/photos with source=<file> + caption
"""
import os
import time
import base64
import requests

from token_store import read_token

GRAPH = "https://graph.facebook.com/v21.0"

# HTTP statuses worth retrying: rate limits + transient server errors.
# A 400 (bad request / bad permissions / wrong id) is NOT retried — it's
# a permanent error, so retrying the identical call just fails again.
RETRYABLE = {429, 500, 502, 503, 504}


def _request_with_retry(method, url, *, retries=3, backoff=5, **kwargs):
    """Call the API, retrying only on transient errors with backoff.

    Permanent errors (e.g. 400) raise immediately with the API's message
    so the real cause is visible instead of being retried pointlessly.
    """
    last = None
    for attempt in range(1, retries + 1):
        resp = requests.request(method, url, **kwargs)
        if resp.status_code < 400:
            return resp
        last = resp
        if resp.status_code in RETRYABLE and attempt < retries:
            wait = backoff * attempt
            print(f"    transient {resp.status_code}, retry {attempt}/{retries} in {wait}s...")
            time.sleep(wait)
            continue
        # permanent error, or out of retries: surface the API's message
        break
    # Raise with the response body so the failure is diagnosable
    detail = ""
    try:
        detail = last.json().get("error", {}).get("message", "")
    except Exception:
        detail = last.text[:200] if last is not None else "no response"
    raise RuntimeError(f"HTTP {last.status_code}: {detail}")


# ---------- shared image hosting (for Instagram) ----------

def _host_image(path):
    """Upload a PNG and return a public URL (imgbb free tier)."""
    key = os.environ["IMGBB_API_KEY"]
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    r = _request_with_retry(
        "POST", "https://api.imgbb.com/1/upload",
        data={"key": key, "image": data}, timeout=60,
    )
    return r.json()["data"]["url"]


# ---------- Instagram ----------

def publish_instagram(image_path, caption, token):
    ig_user = os.environ["IG_USER_ID"]
    image_url = _host_image(image_path)

    r = _request_with_retry(
        "POST", f"{GRAPH}/{ig_user}/media",
        data={"image_url": image_url, "caption": caption, "access_token": token},
        timeout=60,
    )
    creation_id = r.json()["id"]

    time.sleep(5)  # let IG finish processing the container
    r = _request_with_retry(
        "POST", f"{GRAPH}/{ig_user}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=60,
    )
    return r.json().get("id")


# ---------- Facebook Page ----------

def _get_page_token(user_token):
    """Derive the Page access token from the user token.

    A Page photo post must be made with the PAGE's token, not the user
    token. We look it up from the page id so you only store the user token.
    """
    page_id = os.environ["FB_PAGE_ID"]
    r = _request_with_retry(
        "GET", f"{GRAPH}/{page_id}",
        params={"fields": "access_token", "access_token": user_token},
        timeout=30,
    )
    data = r.json()
    if "access_token" not in data:
        raise RuntimeError(
            "Page token not returned. Check that FB_PAGE_ID is correct, you "
            "are an admin of that Page, and the token has pages_show_list + "
            "pages_manage_posts."
        )
    return data["access_token"]


def publish_facebook(image_path, caption, user_token):
    page_id = os.environ["FB_PAGE_ID"]
    page_token = _get_page_token(user_token)

    # Facebook accepts the raw image bytes directly — no hosting needed.
    with open(image_path, "rb") as f:
        r = _request_with_retry(
            "POST", f"{GRAPH}/{page_id}/photos",
            data={"caption": caption, "access_token": page_token},
            files={"source": f},
            timeout=120,
        )
    return r.json().get("post_id") or r.json().get("id")


# ---------- orchestration ----------

def publish_all(image_path, caption):
    """Post to both platforms. Returns a dict of results; a failure on one
    is recorded but does not prevent the other from posting."""
    token = read_token()
    results = {}

    try:
        results["instagram"] = publish_instagram(image_path, caption, token)
        print(f"    Instagram OK: {results['instagram']}")
    except Exception as e:
        results["instagram"] = f"FAILED: {e}"
        print(f"    Instagram FAILED: {e}")

    try:
        results["facebook"] = publish_facebook(image_path, caption, token)
        print(f"    Facebook OK: {results['facebook']}")
    except Exception as e:
        results["facebook"] = f"FAILED: {e}"
        print(f"    Facebook FAILED: {e}")

    # If BOTH failed, raise so the workflow shows red.
    if all(str(v).startswith("FAILED") for v in results.values()):
        raise RuntimeError(f"All platforms failed: {results}")

    return results


def build_caption(word_data, translation):
    lines = [
        f"📖 Word of the Day: {word_data['word'].title()}",
        "",
        word_data.get("definition", ""),
        "",
        f"தமிழ்: {translation['word']} — {translation['gloss']}",
        "",
        "✨ Follow @rya_riyaz for a new word every evening!",
        "🔔 Turn on post notifications so you never miss one.",
        "",
        "#wordoftheday #vocabulary #tamil #languagelearning #english",
    ]
    return "\n".join(lines)
