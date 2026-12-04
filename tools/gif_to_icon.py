#!/usr/bin/env python3
"""Convert one frame of a GIF (default: the last) to a full-screen OLED bitmap.

Prints an `ICON_<NAME>_FULL` snippet (MONO_VLSB, like tools/png_to_icon.py) for
src/icons.py, and writes a 4x preview PNG so the result can be checked by eye.

    python tools/gif_to_icon.py "assets/Rainbow Band/band_preview.gif" --name BAND
"""
import argparse
import sys
from pathlib import Path

from PIL import Image


def image_to_mono_vlsb(img: Image.Image) -> bytes:
    """Pack a mode-1 image as framebuf.MONO_VLSB (same layout as icons.py)."""
    img = img.convert("1")
    w, h = img.size
    px = img.load()
    buf = bytearray(w * ((h + 7) // 8))
    for page in range((h + 7) // 8):
        for x in range(w):
            byte = 0
            for bit in range(8):
                y = page * 8 + bit
                if y < h and px[x, y]:
                    byte |= 1 << bit
            buf[page * w + x] = byte
    return bytes(buf)


def frame_to_mono(gif: Path, frame: int, w: int, h: int, cover: float, invert: bool) -> Image.Image:
    im = Image.open(gif)
    n = im.n_frames
    im.seek(n - 1 if frame < 0 else min(frame, n - 1))
    gray = im.convert("L")
    if invert:
        gray = gray.point(lambda p: 255 - p)
    # Area-average down to the screen, then keep pixels that are mostly ink.
    small = gray.resize((w, h), Image.BOX)
    thr = int(255 * cover)
    return small.point(lambda p: 255 if p >= thr else 0).convert("1")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("gif")
    ap.add_argument("--name", required=True)
    ap.add_argument("--frame", type=int, default=-1, help="-1 = last frame")
    ap.add_argument("--w", type=int, default=128)
    ap.add_argument("--h", type=int, default=64)
    ap.add_argument("--cover", type=float, default=0.25,
                    help="share of a source cell that must be lit to light the pixel")
    ap.add_argument("--invert", action="store_true", help="source is dark-on-light")
    ap.add_argument("--preview", default="")
    a = ap.parse_args()

    mono = frame_to_mono(Path(a.gif), a.frame, a.w, a.h, a.cover, a.invert)
    if a.preview:
        mono.convert("L").resize((a.w * 4, a.h * 4), Image.NEAREST).save(a.preview)
    data = image_to_mono_vlsb(mono)
    name = a.name.upper()
    print(f"# Full-screen {a.w}x{a.h} page for {name} mode (frame {a.frame} of {Path(a.gif).name})")
    print(f"ICON_{name}_FULL_W = {a.w}")
    print(f"ICON_{name}_FULL_H = {a.h}")
    print(f"ICON_{name}_FULL = bytearray((")
    bs = list(data)
    for i in range(0, len(bs), 16):
        print("    " + ", ".join("0x%02x" % b for b in bs[i:i + 16]) + ",")
    print("))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
