"""Post the daily word image to LinkedIn (personal profile or Page).

Uses the versioned REST API:
  1. POST /rest/images?action=initializeUpload  -> uploadUrl + image URN
  2. PUT the JPEG bytes to uploadUrl
  3. POST /rest/posts with the image URN + commentary

Token: LinkedIn self-serve apps get a 60-day access token with NO refresh
token, so it can't renew itself. It lives in the Gist as
linkedin_token.json (written by setup_linkedin_token.py) together with
the author URN and expiry date. The run warns when < 10 days remain.

Secrets / env:
  LINKEDIN_ENABLED  - set to "true" to turn this on
  LINKEDIN_VERSION  - API version header, YYYYMM (default below)
"""
import datetime
import json
import os
import re
import time

import requests

from token_store import _headers, GIST_API

API = "https://api.linkedin.com/rest"
LINKEDIN_TOKEN_FILE = "linkedin_token.json"
DEFAULT_VERSION = "202610"   # LinkedIn supports each version for ~12 months


def _read_creds():
    gid = os.environ["GIST_ID"]
    r = requests.get(f"{GIST_API}/{gid}", headers=_headers(), timeout=30)
    r.raise_for_status()
    files = r.json()["files"]
    if LINKEDIN_TOKEN_FILE not in files:
        raise RuntimeError(f"{LINKEDIN_TOKEN_FILE} missing from the Gist — "
                           "run setup_linkedin_token.py once.")
    data = json.loads(files[LINKEDIN_TOKEN_FILE]["content"])
    exp = data.get("expires_at")
    if exp:
        left = (datetime.datetime.fromisoformat(exp)
                - datetime.datetime.now(datetime.timezone.utc)).days
        if left < 0:
            raise RuntimeError("LinkedIn token expired — re-run setup_linkedin_token.py.")
        if left < 10:
            print(f"    ! LinkedIn token expires in {left} days — "
                  "re-run setup_linkedin_token.py soon.")
    return data["access_token"], data["author_urn"]


def _h(token, json_body=True):
    h = {
        "Authorization": f"Bearer {token}",
        "LinkedIn-Version": os.environ.get("LINKEDIN_VERSION") or DEFAULT_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
    }
    if json_body:
        h["Content-Type"] = "application/json"
    return h


def _escape(text):
    """Posts 'commentary' uses Little Text Format: these chars are reserved
    and must be backslash-escaped or the text gets cut / rejected."""
    return re.sub(r"([\\|{}@\[\]()<>#*_~])", r"\\\1", text)


def _check(r, what):
    if r.status_code >= 400:
        raise RuntimeError(f"LinkedIn {what} failed ({r.status_code}): {r.text[:300]}")
    return r


def publish_linkedin(image_path, caption):
    from publisher import _to_jpeg
    token, author = _read_creds()

    r = _check(requests.post(
        f"{API}/images", params={"action": "initializeUpload"},
        headers=_h(token),
        json={"initializeUploadRequest": {"owner": author}}, timeout=30,
    ), "image init")
    value = r.json()["value"]
    upload_url, image_urn = value["uploadUrl"], value["image"]

    jpg = _to_jpeg(image_path)
    try:
        with open(jpg, "rb") as f:
            _check(requests.put(upload_url, data=f,
                                headers={"Authorization": f"Bearer {token}"},
                                timeout=120), "image upload")
    finally:
        os.remove(jpg)

    # Hashtags are kept clickable: LinkedIn's format is {hashtag|\#|word}
    body = _escape(caption)
    body = re.sub(r"\\#(\w+)", r"{hashtag|\\#|\1}", body)

    post = {
        "author": author,
        "commentary": body,
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED",
                         "targetEntities": [], "thirdPartyDistributionChannels": []},
        "content": {"media": {"id": image_urn, "altText": "Tamil word of the day card"}},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    # The image is processed asynchronously; retry briefly if not ready.
    for attempt in range(4):
        r = requests.post(f"{API}/posts", headers=_h(token), json=post, timeout=60)
        if r.status_code < 400:
            return r.headers.get("x-restli-id") or r.headers.get("x-linkedin-id")
        if attempt < 3 and r.status_code in (400, 422, 429, 500, 503) \
                and ("processing" in r.text.lower() or r.status_code != 400):
            time.sleep(5 * (attempt + 1))
            continue
        _check(r, "post")
