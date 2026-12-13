"""Make the daily YouTube Short with Google's Gemini video model.

Flow:
  1. Ask the Gemini video model (Gemini Omni Flash, Interactions API) for an
     ~8 s vertical clip that ACTS OUT the meaning of today's word, in the
     style of assets/reference.mp4 (trimmed to 3 s, the API's limit for a
     style reference).
  2. Lay our own text on top (English word, Tamil word, meaning, handle),
     rendered with Playwright so the Tamil is always spelt correctly —
     generated video can garble non-Latin script.
  3. Fade to the follow card at the end.

If anything here fails, publisher.py falls back to the simple card Short
from video.py, so the day's upload still happens.

Env:
  GEMINI_API_KEY        - same key the translator uses (needs paid tier)
  GEMINI_VIDEO_MODEL    - default gemini-omni-1.2-flash
  GEMINI_VIDEO_SECONDS  - clip length 4/6/8/10, default 8
  GEMINI_VIDEO_RES      - 360p / 720p (default) / 1080p
"""
import base64
import json
import os
import subprocess
import tempfile
import time

BASE = os.path.dirname(__file__)
REFERENCE = os.path.join(BASE, "assets", "reference.mp4")
MODEL = os.environ.get("GEMINI_VIDEO_MODEL") or "gemini-omni-1.2-flash"
SECONDS = int(os.environ.get("GEMINI_VIDEO_SECONDS") or 8)
RES = os.environ.get("GEMINI_VIDEO_RES") or "720p"
FPS = 30
FOLLOW_SECONDS = 3
FADE = 0.6


def _tmp(suffix):
    fd, p = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    return p


# ---------------------------------------------------------------- prompt

def build_prompt(word_data, translation, has_reference):
    word = word_data["word"]
    meaning = word_data.get("definition") or translation.get("gloss", "")
    example = word_data.get("example") or ""
    style = ("Match the visual style, colour palette, pacing and camera "
             "movement of <VIDEO_REF_0>. " if has_reference else
             "Warm, cinematic, softly lit, gentle camera movement. ")
    return (
        f"A short vertical video that clearly acts out the meaning of the "
        f"English word \"{word}\": {meaning}. "
        + (f"For example: {example}. " if example else "")
        + style
        + "Set it in everyday South Indian (Tamil Nadu) life where it fits. "
        "One continuous, easy-to-read scene with a clear subject. "
        "Keep the top third of the frame calm and uncluttered (a title will "
        "be placed there). Do NOT show any text, letters, captions, signs, "
        "subtitles or logos anywhere in the video. Light ambient sound only, "
        "no speech, no music with lyrics."
    )


# ---------------------------------------------------------------- generation

def _wait_active(client, f, timeout=300):
    t0 = time.time()
    while str(getattr(f, "state", "")).upper().endswith("PROCESSING"):
        if time.time() - t0 > timeout:
            raise RuntimeError("reference video stuck in PROCESSING")
        time.sleep(3)
        f = client.files.get(name=f.name)
    return f


def _trimmed_reference():
    """API style references are limited to 3 s; cut the first 3 s, no audio."""
    if not os.path.exists(REFERENCE):
        return None
    out = _tmp(".mp4")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", REFERENCE, "-t", "3",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", out,
    ], check=True)
    return out


def generate_clip(word_data, translation):
    from google import genai
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                          http_options={"timeout": 900_000})

    parts = []
    ref = _trimmed_reference()
    if ref:
        try:
            up = _wait_active(client, client.files.upload(file=ref))
        finally:
            os.remove(ref)
        parts.append({"type": "video", "uri": up.uri, "mime_type": "video/mp4"})
    prompt = build_prompt(word_data, translation, bool(ref))
    parts.append({"type": "text", "text": prompt})
    print(f"    Gemini video ({MODEL}, {SECONDS}s, {RES})"
          f"{' with style reference' if ref else ''}...")

    interaction = client.interactions.create(
        model=MODEL,
        input=parts,
        response_format={"type": "video", "delivery": "uri",
                         "aspect_ratio": "9:16", "duration": SECONDS,
                         "resolution": RES},
    )
    out = _tmp(".mp4")
    video = interaction.output_video
    if getattr(video, "uri", None):
        f = client.files.get(name=video.uri.rstrip("/").split("/")[-1])
        _wait_active(client, f)
        data = client.files.download(file=video.uri)
    else:
        data = base64.b64decode(video.data)
    with open(out, "wb") as fh:
        fh.write(data)
    return out


# ---------------------------------------------------------------- overlay

OVERLAY_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
html, body {{ width:1080px; height:1920px; background:transparent; }}
body {{ font-family:'Noto Sans','Noto Sans Tamil',sans-serif; color:#fff;
       display:flex; flex-direction:column; justify-content:space-between;
       align-items:center; padding:150px 70px 230px; }}
.card {{ background:rgba(10,38,56,.78); border-radius:36px; padding:42px 50px;
        text-align:center; max-width:940px; box-shadow:0 10px 40px rgba(0,0,0,.35); }}
.kicker {{ font-size:28px; letter-spacing:6px; opacity:.7; text-transform:uppercase; }}
.en {{ font-size:{en_size}px; font-weight:800; margin-top:10px; overflow-wrap:break-word; }}
.rule {{ width:100px; height:4px; background:#e8b04b; margin:22px auto; }}
.ta {{ font-size:{ta_size}px; font-weight:800; line-height:1.2; overflow-wrap:break-word; }}
.gl {{ font-size:36px; opacity:.92; margin-top:14px; line-height:1.4; }}
.handle {{ background:rgba(10,38,56,.78); border-radius:60px; padding:18px 40px;
          font-size:38px; font-weight:700; }}
</style></head><body>
<div class="card">
  <div class="kicker">Word of the Day</div>
  <div class="en">{english}</div>
  <div class="rule"></div>
  <div class="ta">{tamil}</div>
  <div class="gl">{gloss}</div>
</div>
<div class="handle">Follow {handle}</div>
</body></html>"""


def render_overlay(word_data, translation):
    from html import escape
    from playwright.sync_api import sync_playwright
    from renderer import HANDLE
    en, ta = word_data["word"].title(), translation["word"]
    html = OVERLAY_HTML.format(
        english=escape(en), tamil=escape(ta), gloss=escape(translation["gloss"]),
        handle=escape(HANDLE),
        en_size=84 if len(en) <= 12 else 64,
        ta_size=96 if len(ta) <= 8 else (76 if len(ta) <= 13 else 58),
    )
    out = _tmp(".png")
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1080, "height": 1920})
        page.set_content(html)
        page.screenshot(path=out, omit_background=True)
        b.close()
    return out


# ---------------------------------------------------------------- compose

def _has_audio(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a",
                        "-show_entries", "stream=index", "-of", "json", path],
                       capture_output=True, text=True)
    return bool(json.loads(r.stdout or "{}").get("streams"))


def _duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def compose(clip, overlay, follow_path=None, out_path=None):
    from video import _card_clip
    out_path = out_path or _tmp(".mp4")
    dur = _duration(clip)
    base = (f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,fps={FPS},setsar=1[bg];"
            f"[bg][1:v]overlay=0:0:format=auto,format=yuv420p[main]")
    inputs = ["-i", clip, "-loop", "1", "-t", f"{dur:.3f}", "-i", overlay]
    if follow_path:
        inputs += ["-loop", "1", "-t", str(FOLLOW_SECONDS), "-i", follow_path]
        total = dur + FOLLOW_SECONDS - FADE
        fc = (base + f";[2:v]{_card_clip(follow_path, FOLLOW_SECONDS, 1.03)}[fc];"
              f"[main][fc]xfade=transition=fade:duration={FADE}:"
              f"offset={dur - FADE:.3f}[v]")
        nxt = 3
    else:
        total, fc, nxt = dur, base.replace("[main]", "[v]"), 2

    if _has_audio(clip):
        fc += (f";[0:a]apad,atrim=0:{total:.3f},"
               f"afade=t=out:st={max(total - 1.5, 0):.3f}:d=1.5[a]")
        amap = "[a]"
    else:
        inputs += ["-f", "lavfi", "-t", f"{total:.3f}",
                   "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
        amap = f"{nxt}:a"

    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", *inputs,
        "-filter_complex", fc, "-map", "[v]", "-map", amap,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "128k", "-t", f"{total:.3f}",
        "-movflags", "+faststart", out_path,
    ], check=True)
    return out_path


def make_gemini_short(word_data, translation, follow_path=None):
    clip = generate_clip(word_data, translation)
    overlay = render_overlay(word_data, translation)
    try:
        return compose(clip, overlay, follow_path)
    finally:
        for p in (clip, overlay):
            try:
                os.remove(p)
            except OSError:
                pass
