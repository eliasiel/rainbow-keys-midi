#!/usr/bin/env python3
"""Convert a PNG to MONO_VLSB icon snippets for src/icons.py."""

import argparse
from pathlib import Path

from PIL import Image

from bitmap_mono import _downsample_max, image_to_mono_vlsb


def load_mono(path: Path, threshold: int = 180) -> Image.Image:
    img = Image.open(path).convert("RGBA")
    bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
    bg.paste(img, mask=img.split()[3])
    gray = bg.convert("L")
    mono = gray.point(lambda p: 0 if p < threshold else 1, mode="1")
    bbox = mono.getbbox()
    if bbox:
        mono = mono.crop(bbox)
    return mono


def fmt_icon(name: str, w: int, h: int, data: bytes) -> str:
    lines = [
        f"# Small badge ({w}x{h}) for {name} header",
        f"ICON_{name}_W = {w}",
        f"ICON_{name}_H = {h}",
        f"ICON_{name} = bytearray((",
    ]
    bs = list(data)
    for i in range(0, len(bs), 16):
        chunk = bs[i : i + 16]
        lines.append("    " + ", ".join("0x%02x" % b for b in chunk) + ",")
    lines.append("))")
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("png")
    p.add_argument("--name", required=True, help="e.g. SIMON")
    p.add_argument("--small", type=int, default=16)
    p.add_argument("--full-w", type=int, default=128)
    p.add_argument("--full-h", type=int, default=48)
    args = p.parse_args()

    mono = load_mono(Path(args.png))
    small = _downsample_max(mono, args.small, args.small)
    full = _downsample_max(mono, args.full_w, args.full_h)
    name = args.name.upper()
    print(fmt_icon(name, args.small, args.small, image_to_mono_vlsb(small)))
    print()
    print(f"# Blue-area splash ({args.full_w}x{args.full_h}, y=16) when entering {name} mode")
    print(fmt_icon(f"{name}_FULL", args.full_w, args.full_h, image_to_mono_vlsb(full)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
