"""Publish the daily word image to Instagram, a Facebook Page and Threads.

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
import requests

from token_store import read_token, THREADS_TOKEN_FILE

GRAPH = "https://graph.facebook.com/v21.0"
THREADS_GRAPH = "https://graph.threads.net/v1.0"

# HTTP statuses worth retrying: rate limits + transient server errors.
# A 400 (bad request / bad permissions / wrong id) is NOT retried — it's
# a permanent error, so retrying the identical call just fails again.
RETRYABLE = {429, 500, 502, 503, 504}


RETRY_WAITS = (5, 20, 60)   # seconds between attempts; Meta 5xx often clears in a minute


def _request_with_retry(method, url, *, retries=4, **kwargs):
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
            wait = RETRY_WAITS[min(attempt - 1, len(RETRY_WAITS) - 1)]
            print(f"    transient {resp.status_code}, retry {attempt}/{retries} in {wait}s...")
            time.sleep(wait)
            continue
        # permanent error, or out of retries: surface the API's message
        break
    # Raise with the response body so the failure is diagnosable
    detail = ""
    try:
        err = last.json().get("error", {})
        # error_user_msg is often more specific (e.g. why media fetch failed)
        detail = err.get("error_user_msg") or err.get("message", "")
    except Exception:
        detail = last.text[:200] if last is not None else "no response"
    raise RuntimeError(f"HTTP {last.status_code}: {detail}")


# ---------- image hosting on S3 (for Instagram) ----------
#
# Instagram must fetch the image from a public URL. We keep the bucket
# fully PRIVATE and hand Instagram a short-lived PRESIGNED URL instead,
# then delete the object after the post is published.

def _s3_client():
    import boto3
    from botocore.config import Config
    region = os.environ.get("AWS_REGION", "ap-south-1")
    return boto3.client(
        "s3",
        region_name=region,
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        # Force virtual-hosted REGIONAL endpoints. Without this, buckets
        # outside us-east-1 get a generic s3.amazonaws.com URL that issues
        # a 307 redirect to the regional host — and Instagram's media
        # fetcher does NOT follow redirects, so the image download fails
        # with "The media could not be fetched from this URI".
        endpoint_url=f"https://s3.{region}.amazonaws.com",
        config=Config(s3={"addressing_style": "virtual"}, signature_version="s3v4"),
    )


def _to_jpeg(png_path):
    """Convert the rendered PNG to sRGB JPEG in a temp file.

    Instagram's Graph API reliably accepts JPEG; PNG is a known trigger for
    the 'Only photo or video can be accepted as media type' (9004) error.
    We flatten onto a solid background (JPEG has no alpha) and force RGB.
    """
    import tempfile
    from PIL import Image
    im = Image.open(png_path)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (15, 56, 80))  # matches card bg
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    fd, jpg_path = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    im.save(jpg_path, "JPEG", quality=92)
    return jpg_path


def _square(path, size=1080):
    """Fit an image inside a white square canvas (carousel slides all take
    the first slide's 1:1 shape, so non-square slides would get cropped)."""
    import tempfile
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if im.width == im.height:
        return path
    im.thumbnail((size, size), Image.LANCZOS)
    canvas = Image.new("RGB", (size, size), "white")
    canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
    fd, out = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    canvas.save(out, "JPEG", quality=92)
    return out


def _s3_upload_presigned(path):
    """Convert to JPEG, upload to the private bucket, return (key, url).

    The presigned URL is valid 1 hour — plenty for Instagram to fetch it
    during the media-container step. Served as image/jpeg.
    """
    import uuid
    jpg_path = _to_jpeg(path)
    try:
        bucket = os.environ["S3_BUCKET"]
        key = f"wotd/{uuid.uuid4().hex}.jpg"
        s3 = _s3_client()
        s3.upload_file(
            jpg_path, bucket, key,
            ExtraArgs={"ContentType": "image/jpeg"},
        )
        url = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=3600,
        )
        return key, url
    finally:
        try:
            os.remove(jpg_path)
        except OSError:
            pass


def _s3_delete(key):
    try:
        _s3_client().delete_object(Bucket=os.environ["S3_BUCKET"], Key=key)
    except Exception as e:
        # Non-fatal: the post already succeeded; just log leftover object.
        print(f"    (warning) could not delete S3 object {key}: {e}")


# ---------- Instagram ----------

def publish_instagram(image_path, caption, token):
    ig_user = os.environ["IG_USER_ID"]
    s3_key, image_url = _s3_upload_presigned(image_path)

    try:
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
    finally:
        # Delete the image whether or not publishing succeeded — Instagram
        # has already downloaded it by container-creation time.
        _s3_delete(s3_key)


def publish_instagram_carousel(image_paths, caption, token):
    ig_user = os.environ["IG_USER_ID"]
    keys, children = [], []
    try:
        for path in image_paths:
            key, url = _s3_upload_presigned(path)
            keys.append(key)
            r = _request_with_retry(
                "POST", f"{GRAPH}/{ig_user}/media",
                data={"image_url": url, "is_carousel_item": "true",
                      "access_token": token},
                timeout=60,
            )
            children.append(r.json()["id"])

        r = _request_with_retry(
            "POST", f"{GRAPH}/{ig_user}/media",
            data={"media_type": "CAROUSEL", "children": ",".join(children),
                  "caption": caption, "access_token": token},
            timeout=60,
        )
        creation_id = r.json()["id"]
        time.sleep(10)  # let IG finish processing the carousel
        r = _request_with_retry(
            "POST", f"{GRAPH}/{ig_user}/media_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=60,
        )
        return r.json().get("id")
    finally:
        for key in keys:
            _s3_delete(key)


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
    # Pass BYTES, not an open file: a file handle is used up by the first
    # attempt, so a retry would upload an empty file and Facebook answers
    # "(#324) Requires upload file".
    with open(image_path, "rb") as f:
        img = f.read()
    r = _request_with_retry(
        "POST", f"{GRAPH}/{page_id}/photos",
        data={"caption": caption, "access_token": page_token},
        files={"source": (os.path.basename(image_path), img)},
        timeout=120,
    )
    return r.json().get("post_id") or r.json().get("id")


def publish_facebook_multi(image_paths, caption, user_token):
    """Multi-photo Page post: upload each photo unpublished, then attach
    them all to one feed post."""
    import json
    page_id = os.environ["FB_PAGE_ID"]
    page_token = _get_page_token(user_token)
    media_ids = []
    for path in image_paths:
        with open(path, "rb") as f:
            img = f.read()
        r = _request_with_retry(
            "POST", f"{GRAPH}/{page_id}/photos",
            data={"published": "false", "access_token": page_token},
            files={"source": (os.path.basename(path), img)},
            timeout=120,
        )
        media_ids.append(r.json()["id"])
    data = {"message": caption, "access_token": page_token}
    for i, mid in enumerate(media_ids):
        data[f"attached_media[{i}]"] = json.dumps({"media_fbid": mid})
    r = _request_with_retry("POST", f"{GRAPH}/{page_id}/feed", data=data, timeout=60)
    return r.json().get("id")


def preflight_facebook(token):
    """Validate Facebook posting is possible BEFORE we render/post.

    Returns None if OK, or a human-readable reason string if not — so the
    log tells you exactly what to fix instead of a generic Graph API 400.
    """
    page_id = os.environ.get("FB_PAGE_ID", "")
    if not page_id:
        return "FB_PAGE_ID is not set."

    # What Pages can this token administer?
    try:
        r = requests.get(
            f"{GRAPH}/me/accounts",
            params={"fields": "id,name", "access_token": token}, timeout=30,
        )
    except Exception as e:
        return f"could not reach Graph API: {e}"
    if r.status_code >= 400:
        err = r.json().get("error", {}).get("message", r.text[:150])
        return f"token can't list Pages ({err}). Likely missing pages_show_list."

    pages = r.json().get("data", [])
    ids = {p["id"]: p["name"] for p in pages}
    if page_id not in ids:
        # The list can be incomplete (paged, or a system user token). What
        # matters is whether this token can get the Page's own token.
        try:
            _get_page_token(token)
            return None
        except Exception:
            pass
    if not pages:
        return ("token administers no Pages — grant pages_show_list + "
                "pages_manage_posts and ensure you're a Page admin.")
    if page_id not in ids:
        return (f"FB_PAGE_ID {page_id} is not among your Pages "
                f"{list(ids.keys())}. Set it to the correct Page id.")
    return None  # all good


# ---------- Threads ----------
#
# Threads has its own API host and its own token (stored in the Gist as
# threads_token.json). Like Instagram it fetches the image from a URL.
# Optional: skipped unless THREADS_USER_ID is set.

THREADS_TEXT_LIMIT = 500


def _threads_wait(creation_id, token):
    """Meta recommends waiting for a container to finish processing."""
    for _ in range(12):
        time.sleep(5)
        st = requests.get(
            f"{THREADS_GRAPH}/{creation_id}",
            params={"fields": "status,error_message", "access_token": token},
            timeout=30,
        ).json()
        if st.get("status") == "FINISHED":
            return
        if st.get("status") == "ERROR":
            raise RuntimeError(f"Threads container error: {st.get('error_message')}")


def publish_threads(image_paths, caption, token):
    if isinstance(image_paths, str):
        image_paths = [image_paths]
    th_user = os.environ["THREADS_USER_ID"]
    text = caption
    if len(text) > THREADS_TEXT_LIMIT:
        text = text[: THREADS_TEXT_LIMIT - 1].rstrip() + "…"
    keys = []
    try:
        if len(image_paths) == 1:
            key, url = _s3_upload_presigned(image_paths[0])
            keys.append(key)
            r = _request_with_retry(
                "POST", f"{THREADS_GRAPH}/{th_user}/threads",
                data={"media_type": "IMAGE", "image_url": url,
                      "text": text, "access_token": token},
                timeout=60,
            )
        else:
            children = []
            for path in image_paths:
                key, url = _s3_upload_presigned(path)
                keys.append(key)
                r = _request_with_retry(
                    "POST", f"{THREADS_GRAPH}/{th_user}/threads",
                    data={"media_type": "IMAGE", "image_url": url,
                          "is_carousel_item": "true", "access_token": token},
                    timeout=60,
                )
                children.append(r.json()["id"])
            for cid in children:
                _threads_wait(cid, token)
            r = _request_with_retry(
                "POST", f"{THREADS_GRAPH}/{th_user}/threads",
                data={"media_type": "CAROUSEL", "children": ",".join(children),
                      "text": text, "access_token": token},
                timeout=60,
            )
        creation_id = r.json()["id"]
        _threads_wait(creation_id, token)

        r = _request_with_retry(
            "POST", f"{THREADS_GRAPH}/{th_user}/threads_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=60,
        )
        return r.json().get("id")
    finally:
        for key in keys:
            _s3_delete(key)


# ---------- orchestration ----------

def _note_posted(place):
    """Note a successful post, so a later run today doesn't repeat it."""
    path = os.environ.get("POSTED_FILE")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(place + "\n")
        except OSError as e:
            print(f"    (warning) could not note the {place} post: {e}")


def publish_all(image_path, caption, extra_images=None, youtube_title=None):
    """Post to every platform. Returns a dict of results; a failure on one
    is recorded but does not prevent the others from posting.

    extra_images: optional list of additional image paths. When given, each
    platform gets a carousel / multi-photo post (main image first).
    """
    # Places to leave alone: already posted today, or not picked for this run.
    done = set(os.environ.get("DONE", "").split())
    if done:
        print(f"    Skipping (already posted or not picked): {', '.join(sorted(done))}")
    images = [image_path] + [_square(p) for p in (extra_images or [])]
    multi = len(images) > 1
    results = {}

    # Preflight Facebook so a config problem is reported clearly up front
    # (it doesn't stop Instagram from posting).
    token = token_problem = fb_problem = None
    if not {"instagram", "facebook"} <= done:
        try:
            token = read_token()
        except Exception as e:   # don't let this stop Threads / YouTube
            token_problem = f"could not read the token from the Gist: {e}"
    if "facebook" not in done:
        fb_problem = token_problem or preflight_facebook(token)
    if fb_problem:
        print(f"    ⚠ Facebook preflight: {fb_problem}")

    if "instagram" not in done:
        try:
            if token_problem:
                raise RuntimeError(token_problem)
            if multi:
                results["instagram"] = publish_instagram_carousel(images, caption, token)
            else:
                results["instagram"] = publish_instagram(image_path, caption, token)
            _note_posted("instagram")
            print(f"    Instagram OK: {results['instagram']}")
        except Exception as e:
            results["instagram"] = f"FAILED: {e}"
            print(f"    Instagram FAILED: {e}")

    if "facebook" in done:
        pass
    elif fb_problem:
        results["facebook"] = f"SKIPPED: {fb_problem}"
        print(f"    Facebook SKIPPED: {fb_problem}")
    else:
        try:
            if multi:
                results["facebook"] = publish_facebook_multi(images, caption, token)
            else:
                results["facebook"] = publish_facebook(image_path, caption, token)
            _note_posted("facebook")
            print(f"    Facebook OK: {results['facebook']}")
        except Exception as e:
            results["facebook"] = f"FAILED: {e}"
            print(f"    Facebook FAILED: {e}")

    if os.environ.get("THREADS_USER_ID") and "threads" not in done:
        try:
            th_token = read_token(THREADS_TOKEN_FILE)
            if not th_token:
                raise RuntimeError(f"{THREADS_TOKEN_FILE} missing from the Gist")
            results["threads"] = publish_threads(images, caption, th_token)
            _note_posted("threads")
            print(f"    Threads OK: {results['threads']}")
        except Exception as e:
            results["threads"] = f"FAILED: {e}"
            print(f"    Threads FAILED: {e}")

    if os.environ.get("YT_REFRESH_TOKEN") and "youtube" not in done:
        try:
            from video import make_short
            from youtube import upload_short
            follow = images[1] if multi else None
            short = make_short(image_path, follow)
            try:
                results["youtube"] = upload_short(
                    short, youtube_title or "Word of the Day #Shorts", caption)
            finally:
                os.remove(short)
            _note_posted("youtube")
            print(f"    YouTube OK: https://youtube.com/shorts/{results['youtube']}")
        except Exception as e:
            results["youtube"] = f"FAILED: {e}"
            print(f"    YouTube FAILED: {e}")


    # Telegram copy for posting by hand to WhatsApp / ShareChat. Not counted
    # as "posted" below — it's a delivery to you, not a public post.
    telegram = None
    if ("telegram" not in done and os.environ.get("TELEGRAM_BOT_TOKEN")
            and os.environ.get("TELEGRAM_CHAT_ID")):
        short = None
        try:
            from telegram import send_to_telegram
            from video import make_short
            try:
                short = make_short(image_path, images[1] if multi else None)
            except Exception as e:
                print(f"    (Telegram: couldn't build video, sending images only: {e})")
            send_to_telegram(images, caption, short)
            telegram = "sent"
            _note_posted("telegram")
            print("    Telegram OK (for WhatsApp / ShareChat)")
        except Exception as e:
            telegram = f"FAILED: {e}"
            print(f"    Telegram FAILED: {e}")
        finally:
            if short:
                os.remove(short)

    # Fail the run only if NOTHING it tried got posted.
    posted = [v for v in results.values()
              if not str(v).startswith(("FAILED", "SKIPPED"))]
    if results and not posted:
        raise RuntimeError(f"Nothing posted: {results}")

    if telegram:
        results["telegram"] = telegram
    return results


def build_caption(word_data, translation):
    lines = [
        f"📖 Word of the Day: {word_data['word'].title()}",
        "",
        word_data.get("definition", ""),
        "",
        f"தமிழ்: {translation['word']} — {translation['gloss']}",
        "",
        "✨ Follow @rya_perspective for a new word!",
        "🔔 which word you are expecting tommorrow.",
        "",
        "#wordoftheday #vocabulary #tamil #languagelearning #english",
    ]
    return "\n".join(lines)
