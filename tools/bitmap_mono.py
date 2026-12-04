"""MONO_VLSB packing for OLED icons (no Lottie dependency)."""

from PIL import Image


def _downsample_max(img: Image.Image, tw: int, th: int) -> Image.Image:
    """Shrink mode-1/L image; any lit source pixel -> lit output pixel."""
    w, h = img.size
    if w == tw and h == th:
        return img.convert("1")
    sw, sh = w, h
    try:
        import numpy as np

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
