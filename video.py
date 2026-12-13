"""Turn the square word card into a vertical 1080x1920 YouTube Short.

Layout: the 1080x1080 card sits centred on the card's own background
colour, with a slow push-in, then cross-fades to the follow card (if
present). A silent audio track is added because some players and
YouTube's processing behave better with one.
"""
import os
import subprocess
import tempfile

BG = "0x0f3850"        # same navy as the card background
FPS = 30
WORD_SECONDS = 9       # time on the word card
FOLLOW_SECONDS = 3     # time on the follow card
FADE = 0.6


def _card_clip(src, seconds, zoom_to):
    """ffmpeg filter for one image: 2x upscale (smooth zoompan), push-in,
    then pad to 9:16 on the background colour."""
    frames = int(seconds * FPS)
    return (
        f"scale=2160:2160,"
        f"zoompan=z='1+{zoom_to - 1}*on/{frames}':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s=1080x1080:fps={FPS},"
        f"pad=1080:1920:0:420:color={BG},setsar=1,format=yuv420p"
    )


def make_short(card_path, follow_path=None, out_path=None):
    """Render the Short and return its path."""
    if out_path is None:
        fd, out_path = tempfile.mkstemp(suffix=".mp4")
        os.close(fd)

    inputs = ["-loop", "1", "-t", str(WORD_SECONDS), "-i", card_path]
    if follow_path:
        inputs += ["-loop", "1", "-t", str(FOLLOW_SECONDS), "-i", follow_path]
        total = WORD_SECONDS + FOLLOW_SECONDS - FADE
        fc = (
            f"[0:v]{_card_clip(card_path, WORD_SECONDS, 1.06)}[a];"
            f"[1:v]{_card_clip(follow_path, FOLLOW_SECONDS, 1.03)}[b];"
            f"[a][b]xfade=transition=fade:duration={FADE}:"
            f"offset={WORD_SECONDS - FADE}[v]"
        )
        audio_idx = 2
    else:
        total = WORD_SECONDS
        fc = f"[0:v]{_card_clip(card_path, WORD_SECONDS, 1.06)}[v]"
        audio_idx = 1

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", *inputs,
        "-f", "lavfi", "-t", str(total),
        "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-filter_complex", fc,
        "-map", "[v]", "-map", f"{audio_idx}:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        "-movflags", "+faststart", out_path,
    ]
    subprocess.run(cmd, check=True)
    return out_path


if __name__ == "__main__":
    import sys
    print(make_short(*sys.argv[1:3], out_path="short_preview.mp4"))
