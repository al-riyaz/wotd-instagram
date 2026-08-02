"""Publish a single image post to Instagram via the Graph API.

Instagram needs the image at a PUBLIC URL. This uploads the PNG to a host
(imgbb free tier here — swap for S3/Cloudinary if you prefer), then runs
the two-step single-image publish:
  1. create a media container (image_url + caption)
  2. publish the container
"""
import os
import time
import base64
import requests

from token_store import read_token

GRAPH = "https://graph.facebook.com/v21.0"


def _host_image(path):
    """Upload a PNG and return a public URL (imgbb free tier)."""
    key = os.environ["IMGBB_API_KEY"]
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    r = requests.post(
        "https://api.imgbb.com/1/upload",
        data={"key": key, "image": data},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["data"]["url"]


def publish_post(image_path, caption):
    ig_user = os.environ["IG_USER_ID"]
    token = read_token()

    # 1. host + create the media container
    image_url = _host_image(image_path)
    r = requests.post(
        f"{GRAPH}/{ig_user}/media",
        data={
            "image_url": image_url,
            "caption": caption,
            "access_token": token,
        },
        timeout=60,
    )
    r.raise_for_status()
    creation_id = r.json()["id"]

    # 2. publish (small wait lets IG finish processing the container)
    time.sleep(5)
    r = requests.post(
        f"{GRAPH}/{ig_user}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=60,
    )
    r.raise_for_status()
    return r.json().get("id")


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
