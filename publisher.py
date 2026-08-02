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
    return boto3.client(
        "s3",
        region_name=os.environ.get("AWS_REGION", "ap-south-1"),
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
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
