#!/usr/bin/env python3
"""Standalone smoke test for Lottie -> OLED MONO_VLSB conversion.

Runs against assets/animations-lottie/sound.json by default.
Does not need the Pico — previews on the PC (PNG strip + ASCII + optional window).

Usage:
  python tools/test_lottie_bitmap.py
  python tools/test_lottie_bitmap.py path/to/other.json --show
  python tools/test_lottie_bitmap.py --size 16x16 --skip 5
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import lottie_to_bitmap as l2b  # noqa: E402

DEFAULT_JSON = ROOT / "assets" / "animations-lottie" / "sound.json"


def decode_mono_vlsb(buf: bytes, w: int, h: int):
    """Round-trip MONO_VLSB bytes back to a PIL mode-1 image (for verify)."""
    from PIL import Image

    pages = (h + 7) // 8
    expect = w * pages
    if len(buf) != expect:
        raise AssertionError("buffer size %d != %d (w=%d pages=%d)" % (len(buf), expect, w, pages))
    img = Image.new("1", (w, h), 0)
    px = img.load()
    for page in range(pages):
        for x in range(w):
            byte = buf[page * w + x]
            for bit in range(8):
                y = page * 8 + bit
                if y < h and (byte & (1 << bit)):
                    px[x, y] = 1
    return img


def make_strip(monos, cols: int = 8):
    from PIL import Image

    if not monos:
        return None
    w, h = monos[0].size
    rows = (len(monos) + cols - 1) // cols
    strip = Image.new("L", (cols * w, rows * h), 0)
    for i, im in enumerate(monos):
        r, c = divmod(i, cols)
        # mode-1 -> visible gray
        strip.paste(im.convert("L").point(lambda p: 255 if p else 0), (c * w, r * h))
    return strip


def run_test(
    src: Path,
    size: tuple[int, int],
    skip: int,
    threshold: int,
    invert: bool,
    fit: str,
    show: bool,
    max_frames: int | None,
) -> int:
    from PIL import Image

    if not src.is_file():
        print("FAIL: missing", src)
        return 1

    print("=== Lottie bitmap test ===")
    print("src :", src)
    print("size:", "%dx%d" % size, "skip:", skip, "threshold:", threshold, "invert:", invert)

    anim = l2b.load_animation(src)
    print(
        "lottie: %dx%d  fr=%.1f  frames %g..%g  name=%r"
        % (anim.width, anim.height, anim.frame_rate, anim.in_point, anim.out_point, getattr(anim, "name", ""))
    )

    indices = l2b.frame_range(anim, None, None, skip)
    if max_frames is not None:
        indices = indices[: max_frames]
    if not indices:
        print("FAIL: no frames")
        return 1

    with tempfile.TemporaryDirectory(prefix="lottie_bmp_") as td:
        out = Path(td)
        packed = []
        monos = []
        for i, fi in enumerate(indices):
            rgba = l2b.render_frame(anim, fi)
            mono = l2b.to_mono(rgba, size, threshold=threshold, invert=invert, fit=fit)
            raw = l2b.image_to_mono_vlsb(mono)
            # Round-trip check
            back = decode_mono_vlsb(raw, size[0], size[1])
            if back.tobytes() != mono.convert("1").tobytes():
                print("FAIL: MONO_VLSB round-trip mismatch at frame", i)
                return 1
            packed.append(raw)
            monos.append(mono)
            print("  ok frame %d (lottie %d) bytes=%d" % (i, fi, len(raw)))

        # Write artifacts next to default output folder for inspection
        art = ROOT / "assets" / "animations-bitmap" / ("_test_" + src.stem)
        art.mkdir(parents=True, exist_ok=True)
        py_path = art / ("anim_%s_test.py" % src.stem)
        bin_path = art / ("%s_test.olbm" % src.stem)
        fps = float(anim.frame_rate) / max(1, skip)
        l2b.write_bin_pack(bin_path, size[0], size[1], packed)
        l2b.write_python_module(
            py_path, src.stem + "_TEST", size[0], size[1], packed, fps, str(src),
            bin_name=bin_path.name, embed=False,
        )

        strip = make_strip(monos, cols=min(8, len(monos)))
        strip_path = art / "preview_strip.png"
        if strip:
            strip.save(strip_path)

        print("\nASCII preview (frame 0):")
        print(l2b.ascii_preview(monos[0], max_w=64))
        print("\nPASS")
        print("  frames :", len(packed))
        print("  bytes  :", len(packed[0]), "/frame,", len(packed) * len(packed[0]), "total")
        print("  module :", py_path)
        print("  binary :", bin_path)
        print("  strip  :", strip_path)

        if show and strip is not None:
            # Simple playback window via Pillow (blocks until closed / Esc).
            try:
                strip.show(title="lottie bitmap strip")
                # Also flash frames if many
                for im in monos[: min(12, len(monos))]:
                    im.convert("L").point(lambda p: 255 if p else 0).resize(
                        (size[0] * 4, size[1] * 4), Image.Resampling.NEAREST
                    ).show()
            except Exception as e:
                print("show skipped:", e)

    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", nargs="?", type=Path, default=DEFAULT_JSON)
    p.add_argument("--size", type=l2b.parse_size, default=l2b.parse_size("128x48"))
    p.add_argument("--skip", type=int, default=6, help="Keep every Nth frame (default 6 for quick test)")
    p.add_argument("--threshold", type=int, default=32)
    p.add_argument("--invert", action="store_true")
    p.add_argument("--fit", choices=("contain", "stretch"), default="contain")
    p.add_argument("--show", action="store_true", help="Open preview images")
    p.add_argument("--max-frames", type=int, default=16, help="Cap frames for a fast test (default 16)")
    args = p.parse_args(argv)

    src = args.src
    if not src.is_file():
        alt = ROOT / "assets" / "animations-lottie" / src
        if alt.is_file():
            src = alt

    return run_test(
        src=src,
        size=args.size,
        skip=args.skip,
        threshold=args.threshold,
        invert=args.invert,
        fit=args.fit,
        show=args.show,
        max_frames=args.max_frames,
    )


if __name__ == "__main__":
    raise SystemExit(main())
