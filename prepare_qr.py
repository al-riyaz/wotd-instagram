"""One-time / idempotent prep: crop the Instagram nametag QR clean of its
text label so it can be embedded in the post image.

Reads assets/qr_source.png  ->  writes assets/qr_clean.png
Run once locally, or let the workflow run it before the pipeline.
"""
import os
from PIL import Image

BASE = os.path.dirname(__file__)
SRC = os.path.join(BASE, "assets", "qr_source.png")
OUT = os.path.join(BASE, "assets", "qr_clean.png")


def prepare():
    im = Image.open(SRC).convert("RGBA")
    w, h = im.size
    # Tight crop around the QR modules, dropping the bottom handle text strip.
    left, top, right, bottom = int(w * 0.06), int(h * 0.03), int(w * 0.94), int(h * 0.83)
    im.crop((left, top, right, bottom)).save(OUT)
    print("wrote", OUT)


if __name__ == "__main__":
    prepare()
