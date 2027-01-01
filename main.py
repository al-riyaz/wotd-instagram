"""Daily Tamil Word-of-the-Day: scrape -> translate -> render -> post to
Instagram + Facebook Page."""
import os
import sys
import traceback

from scraper import scrape_word
from translator import translate
from renderer import render_post
from publisher import publish_all, build_caption


def main():
    print("1/4 Scraping word of the day...")
    word_data = scrape_word()
    print(f"    -> {word_data['word']}")

    print("2/4 Translating to Tamil...")
    translation = translate(word_data["word"], word_data.get("definition", ""))
    print(f"    -> {translation['word']}")
    if not word_data.get("definition") and translation.get("en"):
        # Scraper found no clean definition: use Gemini's English one.
        word_data["definition"] = translation["en"]
        print("    (definition from Gemini)")

    print("3/4 Rendering post image...")
    image = render_post(word_data, translation)

    caption = build_caption(word_data, translation)
    # Optional second slide (follow card). Delete the file to go back to
    # single-image posts.
    follow_card = os.path.join(os.path.dirname(__file__), "assets", "follow_card.jpg")
    extra = [follow_card] if os.path.exists(follow_card) else []
    from youtube import build_title
    yt_title = build_title(word_data, translation)

    if os.environ.get("TELEGRAM_ONLY", "").lower() == "true":
        telegram_test(image, extra, caption)
        return

    if os.environ.get("DRY_RUN", "").lower() == "true":
        dry_run_preview(word_data, translation, image, extra, caption, yt_title)
        return

    print("4/4 Publishing (Instagram, Facebook, Threads, YouTube Shorts)...")
    publish_all(image, caption, extra_images=extra, youtube_title=yt_title)

    # Keep the token alive: refresh and store the new 60-day token.
    print("Refreshing access token...")
    from token_store import refresh_and_store
    refresh_and_store()


def telegram_test(image, extra, caption):
    """Telegram test: send today's post (album + caption, then the Short)
    to your Telegram only. Nothing goes to the public platforms."""
    from publisher import _square
    from telegram import send_to_telegram
    from video import make_short

    print("4/4 TELEGRAM TEST — sending to Telegram only...")
    if not (os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")):
        raise RuntimeError("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID secrets are not set")
    images = [image] + [_square(p) for p in extra]
    short = make_short(image, images[1] if len(images) > 1 else None)
    try:
        send_to_telegram(images, "🧪 TELEGRAM TEST\n\n" + caption, short)
    finally:
        os.remove(short)
    print("    Telegram OK — check your Telegram")


def dry_run_preview(word_data, translation, image, extra, caption, yt_title):
    """Test run: build everything that WOULD be posted, post nothing.

    Writes the files to dry_run/ (only kept when run on your own computer,
    GitHub stores nothing) and prints the caption to the log and to the
    run's Summary page.
    """
    import shutil
    from publisher import _square
    from video import make_short

    out = os.path.join(os.path.dirname(__file__), "dry_run")
    os.makedirs(out, exist_ok=True)
    print("4/4 DRY RUN — nothing will be posted. Building preview...")

    shutil.copy(image, os.path.join(out, "1_post.png"))
    follow = None
    if extra:
        follow = _square(extra[0])
        shutil.copy(follow, os.path.join(out, "2_follow_card.jpg"))
    make_short(image, follow, os.path.join(out, "youtube_short.mp4"))
    with open(os.path.join(out, "caption.txt"), "w", encoding="utf-8") as f:
        f.write(caption)

    report = "\n".join([
        "## Dry run: what would be posted",
        "",
        f"**Word:** {word_data['word']}  ",
        f"**Definition:** {word_data.get('definition') or '(none)'}  ",
        f"**Tamil:** {translation['word']} — {translation['gloss']}  ",
        f"**YouTube title:** {yt_title}",
        "",
        "**Caption (Instagram / Facebook / Threads / YouTube description):**",
        "",
        "```",
        caption,
        "```",
        "",
        "Images and the Short were built but are not stored on GitHub. To see "
        "them, run the workflow with the Telegram test box ticked.",
    ])
    print(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(report + "\n")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
