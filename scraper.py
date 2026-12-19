"""Scrape the English Word of the Day.

The source site blocks obvious bots (and is stricter with datacenter IPs
such as GitHub Actions runners), so we try three sources in order:

  1. The WOTD page with full browser-like headers.
  2. The official WOTD RSS feed (lighter, less often blocked).
  3. A real headless Chromium via Playwright (already installed in CI).

Every source ends up as HTML that goes through the same parser.
"""
import re
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup

URL = "https://www.merriam-webster.com/word-of-the-day"
RSS_URL = "https://www.merriam-webster.com/wotd/feed/rss2"

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
              "image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}


def _clean(text):
    return " ".join(text.split()) if text else None


# --------------------------------------------------------------------------
# Source 1 / 3: the full WOTD page (fetched by requests or by Playwright)
# --------------------------------------------------------------------------
def _parse_page(html):
    soup = BeautifulSoup(html, "html.parser")

    def meta(prop):
        tag = soup.find("meta", property=prop) or soup.find("meta", attrs={"name": prop})
        return tag["content"].strip() if tag and tag.get("content") else None

    # Word: from og:title "Word of the Day: Comely"
    og_title = meta("og:title") or ""
    word = og_title.split(":", 1)[-1].strip() if ":" in og_title else None

    # Part of speech + pronunciation, e.g. "adjective KUM-lee"
    pos_pron = None
    pos_tag = soup.select_one(".word-attributes, .main-attr, .word-syllables")
    if pos_tag:
        pos_pron = _clean(pos_tag.get_text(" ", strip=True))

    # Definition: "What It Means" paragraph
    definition = None
    wim = soup.find(string=re.compile(r"What It Means", re.I))
    if wim:
        heading = wim.find_parent()
        p = heading.find_next("p") if heading else None
        if p:
            definition = _clean(p.get_text(" ", strip=True))
    if not definition:
        definition = meta("og:description")
    if definition and _is_boilerplate(definition):
        definition = None

    # Example sentence (line starting with //)
    example = None
    for p in soup.find_all("p"):
        txt = p.get_text(" ", strip=True)
        if txt.startswith("//"):
            example = txt.lstrip("/ ").strip()
            break

    # Slug/date from og:url -> comely-2026-07-31
    og_url = meta("og:url") or ""
    slug = og_url.rstrip("/").split("/")[-1] if og_url else None

    if not word:
        raise RuntimeError("Could not parse word — page structure may have changed.")

    return {
        "word": word,
        "pos_pron": pos_pron,
        "definition": definition,
        "example": example,
        "slug": slug,
        "source_url": og_url or URL,
    }


def _fetch_with_requests():
    session = requests.Session()
    resp = session.get(URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return _parse_page(resp.text)


def _fetch_with_playwright():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        try:
            context = browser.new_context(
                user_agent=BROWSER_UA,
                locale="en-US",
                viewport={"width": 1366, "height": 900},
            )
            page = context.new_page()
            resp = page.goto(URL, wait_until="domcontentloaded", timeout=45000)
            if resp is not None and resp.status >= 400:
                raise RuntimeError(f"Playwright got HTTP {resp.status}")
            page.wait_for_selector('meta[property="og:title"]', state="attached", timeout=15000)
            html = page.content()
        finally:
            browser.close()
    return _parse_page(html)


# --------------------------------------------------------------------------
# Source 2: the RSS feed
# --------------------------------------------------------------------------
def _parse_rss(xml_text):
    root = ET.fromstring(xml_text)
    item = root.find("./channel/item")
    if item is None:
        raise RuntimeError("RSS feed has no items.")

    word = _clean(item.findtext("title"))
    if word:
        word = word[0].upper() + word[1:]  # match the page's "Comely" style
    link = (item.findtext("link") or "").strip()
    desc_html = item.findtext("description") or ""
    soup = BeautifulSoup(desc_html, "html.parser")
    paras = [_clean(p.get_text(" ", strip=True)) for p in soup.find_all("p")]
    paras = [p for p in paras if p]

    # Drop boilerplate: the feed's intro line ("Merriam-Webster's Word of
    # the Day for December 18, 2026 is:"), "See the entry" links and the
    # long "Did You Know?" section — none of these is a definition.
    # Everything from "Did You Know?" on is background trivia, not the
    # definition, so stop reading there.
    for i, p in enumerate(paras):
        if re.match(r"did you know", p, re.I):
            paras = paras[:i]
            break
    paras = [p for p in paras if not _is_boilerplate(p)]

    pos_pron = definition = example = None
    for p in paras:
        if example is None and p.startswith("//"):
            example = p.lstrip("/ ").strip()
        elif pos_pron is None and "•" in p:
            # "Comely • \KUM-lee\ • adjective" -> "adjective \KUM-lee\"
            parts = [x.strip() for x in p.split("•")[1:] if x.strip()]
            pos_pron = " ".join(reversed(parts)) or None
        elif definition is None and word and re.search(r"\bmeans?\b", p, re.I):
            definition = p
    if definition is None:
        # First real paragraph that isn't the headword line or example
        definition = next((p for p in paras if "•" not in p and not p.startswith("//")), None)

    if not word:
        raise RuntimeError("Could not parse word from RSS feed.")

    slug = link.rstrip("/").split("/")[-1] if link else None
    return {
        "word": word,
        "pos_pron": pos_pron,
        "definition": definition,
        "example": example,
        "slug": slug,
        "source_url": link or URL,
    }


_BOILERPLATE = re.compile(
    r"merriam|word of the day for|^see the entry|^did you know|^examples?:?$"
    r"|^what it means|^// ?$|^podcast|^subscribe|is:$",
    re.I,
)


def _is_boilerplate(p):
    return bool(_BOILERPLATE.search(p.strip()))


def _fetch_rss():
    headers = dict(HEADERS, Accept="application/rss+xml,application/xml;q=0.9,*/*;q=0.8")
    resp = requests.get(RSS_URL, headers=headers, timeout=20)
    resp.raise_for_status()
    return _parse_rss(resp.text)


# --------------------------------------------------------------------------
def scrape_word():
    errors = []
    for name, fn in (
        ("page", _fetch_with_requests),
        ("rss", _fetch_rss),
        ("playwright", _fetch_with_playwright),
    ):
        try:
            data = fn()
            print(f"    (source: {name})")
            return data
        except Exception as exc:  # try the next source
            print(f"    {name} failed: {exc}")
            errors.append(f"{name}: {exc}")
    raise RuntimeError("All word-of-the-day sources failed -> " + " | ".join(errors))


if __name__ == "__main__":
    import json
    print(json.dumps(scrape_word(), indent=2, ensure_ascii=False))
