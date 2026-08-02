"""Render a single 1080x1080 PNG for the Tamil word of the day.

Uses an HTML template screenshotted with Playwright. Browser font
fallback handles Tamil glyphs, so we avoid the Pillow font-bundling
headache. The Instagram follow QR (assets/qr_clean.png) is embedded as a
base64 data URI so it renders inline and stays scannable.
"""
import os
import base64
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(__file__)
OUT_DIR = os.path.join(BASE, "assets")
OUT_PATH = os.path.join(OUT_DIR, "post.png")
QR_PATH = os.path.join(OUT_DIR, "qr_clean.png")
HANDLE = "@rya_riyaz"


def _qr_data_uri():
    with open(QR_PATH, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return f"data:image/png;base64,{b64}"


POST_HTML = """
<!doctype html><html><head><meta charset="utf-8">
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{
    width:1080px; height:1080px;
    background:#0f3850;
    font-family:'Noto Sans','Noto Sans Tamil',sans-serif;
    color:#ffffff; text-align:center; position:relative;
    display:flex; flex-direction:column; align-items:center;
  }}
  .content {{
    flex:1; display:flex; flex-direction:column;
    justify-content:center; align-items:center; padding:80px 90px 0;
  }}
  .kicker  {{ font-size:30px; letter-spacing:6px; text-transform:uppercase; opacity:.6; margin-bottom:24px; }}
  .english {{ font-size:72px; font-weight:800; margin-bottom:10px; }}
  .pos     {{ font-size:28px; opacity:.55; margin-bottom:44px; font-style:italic; }}
  .rule    {{ width:110px; height:3px; background:#e8b04b; margin-bottom:44px; }}
  .tamil   {{ font-size:118px; font-weight:800; line-height:1.15; margin-bottom:26px; }}
  .gloss   {{ font-size:46px; font-weight:400; opacity:.9; max-width:840px; line-height:1.45; }}

  /* Follow CTA bar */
  .cta {{
    width:100%; background:rgba(255,255,255,.06);
    border-top:1px solid rgba(255,255,255,.12);
    display:flex; align-items:center; justify-content:center; gap:26px;
    padding:26px 40px; height:180px;
  }}
  .cta img {{ width:128px; height:128px; border-radius:14px; background:#fff; padding:8px; }}
  .cta-text {{ text-align:left; }}
  .cta-follow {{ font-size:34px; font-weight:800; letter-spacing:1px; }}
  .cta-handle {{ font-size:32px; opacity:.8; margin-top:4px; }}
  .cta-sub    {{ font-size:22px; opacity:.5; margin-top:6px; }}
</style></head>
<body>
  <div class="content">
    <div class="kicker">Word of the Day</div>
    <div class="english">{english}</div>
    <div class="pos">{pos}</div>
    <div class="rule"></div>
    <div class="tamil">{tamil}</div>
    <div class="gloss">{gloss}</div>
  </div>
  <div class="cta">
    <img src="{qr}" alt="Instagram QR"/>
    <div class="cta-text">
      <div class="cta-follow">FOLLOW FOR A WORD DAILY</div>
      <div class="cta-handle">{handle}</div>
      <div class="cta-sub">scan the code · தினமும் ஒரு சொல்</div>
    </div>
  </div>
</body></html>
"""


def render_post(word_data, translation):
    os.makedirs(OUT_DIR, exist_ok=True)
    html = POST_HTML.format(
        english=word_data["word"],
        pos=word_data.get("pos_pron", "") or "",
        tamil=translation["word"],
        gloss=translation["gloss"],
        qr=_qr_data_uri(),
        handle=HANDLE,
    )
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_viewport_size({"width": 1080, "height": 1080})
        page.set_content(html)
        page.screenshot(path=OUT_PATH)
        browser.close()
    return OUT_PATH


if __name__ == "__main__":
    demo_word = {"word": "comely", "pos_pron": "adjective KUM-lee"}
    demo_tr = {"word": "அழகான", "gloss": "இனிமையான தோற்றமுடைய"}
    print(render_post(demo_word, demo_tr))
