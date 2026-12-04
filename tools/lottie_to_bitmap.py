#!/usr/bin/env python3
"""Convert Lottie JSON animations to OLED MONO_VLSB bitmaps.

Output matches MicroPython framebuf.MONO_VLSB used by this project's
SSD1306 / icons.py blit helpers.

Usage:
  python tools/lottie_to_bitmap.py assets/animations-lottie/sound.json
  python tools/lottie_to_bitmap.py sound.json -o out --size 128x48 --skip 3
  python tools/lottie_to_bitmap.py sound.json --py src/anim_sound.py --name SOUND

Requires: pillow, lottie, cairosvg (and cairo).
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, ImageFilter

try:
    from lottie.importers.core import import_lottie
    from lottie.exporters.cairo import export_png
except ImportError as e:
    sys.exit(
        "Missing dependency: %s\n"
        "Install with: pip install lottie pillow cairosvg"
        % e
    )

ROOT = Path(__file__).resolve().parents[1]


def parse_size(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d+)\s*[xX]\s*(\d+)\s*", text)
    if not m:
        raise argparse.ArgumentTypeError("size must look like 128x48")
    w, h = int(m.group(1)), int(m.group(2))
    if w < 1 or h < 1:
        raise argparse.ArgumentTypeError("size must be positive")
    return w, h


def load_animation(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return import_lottie(f)


def frame_range(anim, start: int | None, end: int | None, skip: int) -> list[int]:
    ip = int(math.floor(anim.in_point))
    op = int(math.ceil(anim.out_point))
    # Lottie out_point is exclusive in practice for last drawable frame.
    last = max(ip, op - 1)
    a = ip if start is None else max(ip, start)
    b = last if end is None else min(last, end)
    if b < a:
        return []
    return list(range(a, b + 1, max(1, skip)))


def render_frame(anim, frame: int) -> Image.Image:
    buf = BytesIO()
    export_png(anim, buf, frame=frame, dpi=96)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


def to_mono(
    img: Image.Image,
    size: tuple[int, int],
    threshold: int = 32,
    invert: bool = False,
    fit: str = "contain",
    supersample: int = 4,
    dilate: int = 1,
) -> Image.Image:
    """Resize + threshold to 1-bit. White (1) = lit OLED pixel.

    Detail-preserving path:
      1) supersample RGBA (LANCZOS) so thin AA strokes become solid
      2) alpha+luma silhouette with soft edge keep
      3) optional dilate so 1px lines survive max-pool
      4) autocrop empty margins
      5) max-pool down to OLED size
    """
    tw, th = size
    rgba = img.convert("RGBA")

    # Upscale first when source is small (e.g. 100x100 Lottie).
    ss = max(1, int(supersample))
    if ss > 1:
        rgba = rgba.resize(
            (rgba.width * ss, rgba.height * ss), Image.Resampling.LANCZOS
        )

    _r, _g, _b, a = rgba.split()
    lum = rgba.convert("RGB").convert("L")

    # Soft silhouette: keep faint AA fringe (low alpha / mid luma).
    a_bin = a.point(lambda p: 255 if p >= 10 else 0, mode="L")
    soft_a = a.point(lambda p: 255 if p >= 4 else 0, mode="L")
    lum_bin = lum.point(lambda p: 255 if p >= max(8, threshold // 2) else 0, mode="L")
    bright = lum.point(lambda p: 255 if p >= threshold else 0, mode="L")
    edge = ImageChops.multiply(soft_a, ImageChops.lighter(lum_bin, bright))
    content_l = ImageChops.lighter(a_bin, edge)
    content = content_l.convert("1")
    if invert:
        content = ImageOps.invert(content.convert("L")).convert("1")

    for _ in range(max(0, int(dilate))):
        content = _dilate_1bit(content)

    content = _autocrop_1bit(content, pad=max(2, 2 * ss))

    if fit == "stretch":
        return _downsample_max(content, tw, th)

    scale = min(tw / content.width, th / content.height)
    nw = max(1, int(round(content.width * scale)))
    nh = max(1, int(round(content.height * scale)))
    scaled = _downsample_max(content, nw, nh)
    out = Image.new("1", (tw, th), 0)
    out.paste(scaled, ((tw - nw) // 2, (th - nh) // 2))
    return out


def _dilate_1bit(img: Image.Image) -> Image.Image:
    """3x3 max dilate — thickens strokes so they survive downscale."""
    if img.mode != "1":
        img = img.convert("1")
    try:
        import numpy as np
        arr = (np.array(img.convert("L"), dtype=np.uint8) > 0)
        h, w = arr.shape
        out = arr.copy()
        # OR with shifts (edge-safe)
        out[1:, :] |= arr[:-1, :]
        out[:-1, :] |= arr[1:, :]
        out[:, 1:] |= arr[:, :-1]
        out[:, :-1] |= arr[:, 1:]
        out[1:, 1:] |= arr[:-1, :-1]
        out[1:, :-1] |= arr[:-1, 1:]
        out[:-1, 1:] |= arr[1:, :-1]
        out[:-1, :-1] |= arr[1:, 1:]
        return Image.fromarray((out.astype(np.uint8) * 255), mode="L").convert("1")
    except ImportError:
        return img.filter(ImageFilter.MaxFilter(3)).convert("1")


def _autocrop_1bit(img: Image.Image, pad: int = 0) -> Image.Image:
    """Crop to lit pixels (+ pad). No-op if empty."""
    if img.mode != "1":
        img = img.convert("1")
    # getbbox works on mode L better
    box = img.convert("L").getbbox()
    if not box:
        return img
    l, t, r, b = box
    l = max(0, l - pad)
    t = max(0, t - pad)
    r = min(img.width, r + pad)
    b = min(img.height, b + pad)
    return img.crop((l, t, r, b))


def _downsample_max(img: Image.Image, tw: int, th: int) -> Image.Image:
    """Max-pool style resize for mode-1 images (preserves thin strokes)."""
    if img.mode != "1":
        img = img.convert("1")
    sw, sh = img.size
    if (sw, sh) == (tw, th):
        return img
    try:
        import numpy as np
        # mode-1 load as 0/255
        arr = np.array(img.convert("L"), dtype=np.uint8)
        out = np.zeros((th, tw), dtype=np.uint8)
        for y in range(th):
            y0 = (y * sh) // th
            y1 = max(y0 + 1, ((y + 1) * sh) // th)
            for x in range(tw):
                x0 = (x * sw) // tw
                x1 = max(x0 + 1, ((x + 1) * sw) // tw)
                if arr[y0:y1, x0:x1].any():
                    out[y, x] = 255
        return Image.fromarray(out, mode="L").convert("1")
    except ImportError:
        src = img.load()
        out = Image.new("1", (tw, th), 0)
        dst = out.load()
        for y in range(th):
            y0 = (y * sh) // th
            y1 = max(y0 + 1, ((y + 1) * sh) // th)
            for x in range(tw):
                x0 = (x * sw) // tw
                x1 = max(x0 + 1, ((x + 1) * sw) // tw)
                lit = 0
                for yy in range(y0, y1):
                    for xx in range(x0, x1):
                        if src[xx, yy]:
                            lit = 1
                            break
                    if lit:
                        break
                dst[x, y] = lit
        return out


def image_to_mono_vlsb(img: Image.Image) -> bytes:
    """Pack a mode-1 PIL image into framebuf.MONO_VLSB bytes.

    Layout: for each 8-pixel-tall page, then each x column, one byte with
    bit0 = top of that page (same as MicroPython / icons.py).
    Height is padded up to a multiple of 8.
    """
    if img.mode != "1":
        img = img.convert("1")
    w, h = img.size
    pages = (h + 7) // 8
    buf = bytearray(w * pages)
    px = img.load()
    for page in range(pages):
        for x in range(w):
            byte = 0
            for bit in range(8):
                y = page * 8 + bit
                if y < h and px[x, y]:
                    byte |= 1 << bit
            buf[page * w + x] = byte
    return bytes(buf)


def ascii_preview(img: Image.Image, max_w: int = 64) -> str:
    """Tiny terminal preview ( lit=#  off=. )."""
    w, h = img.size
    scale = max(1, w // max_w)
    lines = []
    px = img.load()
    for y in range(0, h, scale * 2):
        row = []
        for x in range(0, w, scale):
            on = False
            for dy in range(min(scale * 2, h - y)):
                for dx in range(min(scale, w - x)):
                    if px[x + dx, y + dy]:
                        on = True
                        break
                if on:
                    break
            row.append("#" if on else ".")
        lines.append("".join(row))
    return "\n".join(lines)


def write_python_module(
    path: Path,
    name: str,
    width: int,
    height: int,
    frames: list[bytes],
    fps: float,
    source: str,
    bin_name: str | None = None,
    embed: bool = False,
) -> None:
    """Emit a MicroPython-friendly module.

    Default: tiny loader that reads sibling .olbm (safe for Pico flash/RAM).
    embed=True: huge bytearray source (host-only; hangs Pico uploads).
    """
    safe = re.sub(r"[^A-Z0-9_]", "_", name.upper())
    pages = (height + 7) // 8
    path.parent.mkdir(parents=True, exist_ok=True)
    blit_name = "blit_%s" % safe.lower()
    frame_bytes = len(frames[0]) if frames else 0
    olbm = bin_name or (path.stem.replace("anim_", "") + ".olbm")
    if not olbm.endswith(".olbm"):
        olbm += ".olbm"

    if not embed:
        # Keep this tiny: MicroPython chokes on 100KB+ hex .py uploads.
        text = '''# Auto-generated by tools/lottie_to_bitmap.py - do not edit by hand.
# Tiny Pico loader; pixel data is in sibling .olbm (not embedded in this .py).
# source: {source}

import framebuf

{safe}_W = {width}
{safe}_H = {height}
{safe}_FPS = {fps:.3f}
{safe}_N = {n}
{safe}_FRAME_BYTES = {frame_bytes}
_OLBM = "{olbm}"
_HDR = 15
_data = None
_scratch = None


def _open_olbm():
    names = [_OLBM]
    try:
        here = __file__.rsplit("/", 1)[0]
        if here == __file__:
            here = __file__.rsplit("\\\\", 1)[0]
        if here and here != __file__:
            names.insert(0, here + "/" + _OLBM)
    except Exception:
        pass
    last = None
    for name in names:
        try:
            return open(name, "rb")
        except OSError as e:
            last = e
    raise last


def _load():
    global _data
    if _data is not None:
        return _data
    f = _open_olbm()
    try:
        raw = f.read()
    finally:
        f.close()
    if raw[:4] != b"OLBM":
        raise ValueError("bad olbm magic")
    _data = memoryview(raw)
    return _data


def {safe_l}_frame(frame_i):
    global _scratch
    data = _load()
    i = frame_i % {safe}_N
    off = _HDR + i * {safe}_FRAME_BYTES
    mv = data[off:off + {safe}_FRAME_BYTES]
    if _scratch is None:
        _scratch = bytearray({safe}_FRAME_BYTES)
    _scratch[:] = mv
    return _scratch


def {blit}(oled, frame_i, x=0, y=0):
    buf = {safe_l}_frame(frame_i)
    fb = framebuf.FrameBuffer(buf, {safe}_W, {safe}_H, framebuf.MONO_VLSB)
    oled.blit(fb, x, y)
'''.format(
            source=source.replace("\\", "/"),
            safe=safe,
            safe_l=safe.lower(),
            blit=blit_name,
            width=width,
            height=height,
            fps=fps,
            n=len(frames),
            frame_bytes=frame_bytes,
            olbm=olbm,
        )
        path.write_text(text, encoding="utf-8")
        return

    # Host-only embedded form (large; do not upload to Pico).
    lines = [
        "# Auto-generated by tools/lottie_to_bitmap.py - EMBEDDED (host only).",
        "# WARNING: too large for Pico upload/import. Use default .olbm loader instead.",
        "# source: %s" % source.replace("\\", "/"),
        "",
        "import framebuf",
        "",
        "%s_W = %d" % (safe, width),
        "%s_H = %d" % (safe, height),
        "%s_FPS = %.3f" % (safe, fps),
        "%s_N = %d" % (safe, len(frames)),
        "",
        "%s_FRAMES = (" % safe,
    ]
    for i, raw in enumerate(frames):
        hexes = ", ".join("0x%02x" % b for b in raw)
        lines.append("    # frame %d (%d bytes, %dx%d pages=%d)" % (
            i, len(raw), width, height, pages))
        lines.append("    bytearray((%s,))," % hexes)
    lines += [
        ")",
        "",
        "",
        "def %s(oled, frame_i, x=0, y=0):" % blit_name,
        "    i = frame_i %% %s_N" % safe,
        "    buf = %s_FRAMES[i]" % safe,
        "    fb = framebuf.FrameBuffer(buf, {0}_W, {0}_H, framebuf.MONO_VLSB)".format(safe),
        "    oled.blit(fb, x, y)",
        "",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_bin_pack(path: Path, width: int, height: int, frames: list[bytes]) -> None:
    """Packed binary: magic + header + contiguous MONO_VLSB frames.

    Header (little-endian):
      0..3   magic b'OLBM'
      4      version = 1
      5..6   width u16
      7..8   height u16
      9..10  n_frames u16
      11..14 frame_bytes u32
    """
    if not frames:
        raise ValueError("no frames")
    frame_bytes = len(frames[0])
    for fr in frames:
        if len(fr) != frame_bytes:
            raise ValueError("inconsistent frame sizes")
    hdr = bytearray()
    hdr += b"OLBM"
    hdr.append(1)
    hdr += width.to_bytes(2, "little")
    hdr += height.to_bytes(2, "little")
    hdr += len(frames).to_bytes(2, "little")
    hdr += frame_bytes.to_bytes(4, "little")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(hdr)
        for fr in frames:
            f.write(fr)


def convert(
    src: Path,
    out_dir: Path,
    size: tuple[int, int],
    skip: int = 1,
    start: int | None = None,
    end: int | None = None,
    threshold: int = 32,
    invert: bool = False,
    fit: str = "contain",
    save_png: bool = True,
    py_path: Path | None = None,
    bin_path: Path | None = None,
    name: str | None = None,
    preview: bool = False,
    embed: bool = False,
    supersample: int = 4,
    dilate: int = 1,
) -> dict:
    anim = load_animation(src)
    frames_idx = frame_range(anim, start, end, skip)
    if not frames_idx:
        raise RuntimeError("no frames selected")

    out_dir.mkdir(parents=True, exist_ok=True)
    png_dir = out_dir / "png"
    if save_png:
        png_dir.mkdir(parents=True, exist_ok=True)

    packed: list[bytes] = []
    monos: list[Image.Image] = []
    w, h = size

    for i, fi in enumerate(frames_idx):
        rgba = render_frame(anim, fi)
        mono = to_mono(
            rgba, size,
            threshold=threshold, invert=invert, fit=fit,
            supersample=supersample, dilate=dilate,
        )
        raw = image_to_mono_vlsb(mono)
        packed.append(raw)
        monos.append(mono)
        if save_png:
            mono_rgb = mono.convert("L").point(lambda p: 255 if p else 0)
            mono_rgb.save(png_dir / ("frame_%04d.png" % i))
        print("frame %d/%d (lottie %d) -> %d bytes" % (
            i + 1, len(frames_idx), fi, len(raw)))

    stem = name or src.stem
    if bin_path is None:
        bin_path = out_dir / ("%s.olbm" % stem)
    write_bin_pack(bin_path, w, h, packed)
    print("wrote", bin_path)

    if py_path is None:
        py_path = out_dir / ("anim_%s.py" % stem)
    # Effective playback fps after skip.
    fps = float(anim.frame_rate) / max(1, skip)
    write_python_module(
        py_path, stem, w, h, packed, fps, str(src),
        bin_name=bin_path.name, embed=embed,
    )
    print("wrote", py_path, "(embed)" if embed else "(olbm loader)")

    if preview and monos:
        print("\nASCII preview (first frame):")
        print(ascii_preview(monos[0]))

    return {
        "frames": len(packed),
        "width": w,
        "height": h,
        "bytes_per_frame": len(packed[0]),
        "py": str(py_path),
        "bin": str(bin_path),
        "fps": fps,
        "indices": frames_idx,
    }


def build_argparser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src", type=Path, help="Lottie .json path")
    p.add_argument(
        "-o", "--out", type=Path, default=None,
        help="Output folder (default: assets/animations-bitmap/<name>)",
    )
    p.add_argument("--size", type=parse_size, default=parse_size("128x48"),
                   help="OLED bitmap size WxH (default 128x48 splash area)")
    p.add_argument("--skip", type=int, default=3,
                   help="Keep every Nth Lottie frame (default 3)")
    p.add_argument("--start", type=int, default=None, help="First Lottie frame")
    p.add_argument("--end", type=int, default=None, help="Last Lottie frame (inclusive)")
    p.add_argument("--threshold", type=int, default=32, help="1-bit luminance cutoff 0..255")
    p.add_argument("--invert", action="store_true", help="Invert luminance before threshold")
    p.add_argument("--fit", choices=("contain", "stretch"), default="contain")
    p.add_argument("--supersample", type=int, default=4,
                   help="Upscale factor before 1-bit (default 4; helps small Lotties)")
    p.add_argument("--dilate", type=int, default=1,
                   help="Dilate passes after threshold (default 1; keeps thin lines)")
    p.add_argument("--no-png", action="store_true", help="Skip PNG preview frames")
    p.add_argument("--py", type=Path, default=None, help="Python module output path")
    p.add_argument("--bin", type=Path, default=None, help=".olbm binary output path")
    p.add_argument("--name", type=str, default=None, help="Symbol prefix (default: file stem)")
    p.add_argument("--preview", action="store_true", help="Print ASCII preview of frame 0")
    p.add_argument(
        "--embed", action="store_true",
        help="Embed frames as hex in .py (HOST ONLY; will hang Pico uploads)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_argparser().parse_args(argv)
    src = args.src
    if not src.is_file():
        # Allow bare names under assets/animations-lottie/
        alt = ROOT / "assets" / "animations-lottie" / src
        if alt.is_file():
            src = alt
        else:
            print("not found:", args.src)
            return 1

    out = args.out
    if out is None:
        out = ROOT / "assets" / "animations-bitmap" / src.stem

    info = convert(
        src=src,
        out_dir=out,
        size=args.size,
        skip=args.skip,
        start=args.start,
        end=args.end,
        threshold=args.threshold,
        invert=args.invert,
        fit=args.fit,
        save_png=not args.no_png,
        py_path=args.py,
        bin_path=args.bin,
        name=args.name,
        preview=args.preview,
        embed=args.embed,
        supersample=args.supersample,
        dilate=args.dilate,
    )
    print(
        "done: %d frames %dx%d (%d B/frame) fps~%.1f"
        % (info["frames"], info["width"], info["height"],
           info["bytes_per_frame"], info["fps"])
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
