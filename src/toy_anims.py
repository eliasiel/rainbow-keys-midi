# OLED Lottie bitmap animations (.olbm).
# Used by toy_ui (boot song intro + song-start sound during count-in).
#
# Files live in anims/<id>.olbm (see anims/catalog.py).
# load() keeps one full pack in RAM (~25-90KB). Prefer open_stream()
# when a .sev is already resident (sound pack is ~90KB).
#
# Example:
#   stream = open_stream("sound")
#   blit_stream_timed(oled, stream, t0)

import framebuf
import time

try:
    from anims.catalog import CATALOG, ANIM_IDS
except ImportError:
    # Flat import if anims is not a package on older uploads
    try:
        from catalog import CATALOG, ANIM_IDS  # type: ignore
    except ImportError:
        CATALOG = {}
        ANIM_IDS = ()

_HDR = 15
_active = None  # type: ignore
_active_id = None
_scratch = None


class OlbmAnim:
    """Lazy-loaded MONO_VLSB frame pack."""

    def __init__(self, anim_id, meta, data):
        self.id = anim_id
        self.w = meta["w"]
        self.h = meta["h"]
        self.n = meta["n"]
        self.fps = meta["fps"]
        self._data = memoryview(data)
        fb = int.from_bytes(data[11:15], "little")
        self.frame_bytes = fb

    def frame(self, frame_i):
        global _scratch
        i = frame_i % self.n
        off = _HDR + i * self.frame_bytes
        mv = self._data[off : off + self.frame_bytes]
        if _scratch is None or len(_scratch) != self.frame_bytes:
            _scratch = bytearray(self.frame_bytes)
        _scratch[:] = mv
        return _scratch

    def blit(self, oled, frame_i, x=0, y=0):
        buf = self.frame(frame_i)
        ow = getattr(oled, "width", self.w)
        oh = getattr(oled, "height", self.h)
        # Full-screen fast path: copy straight into SSD1306 buffer.
        if (
            x == 0
            and y == 0
            and self.w == ow
            and self.h == oh
            and hasattr(oled, "buffer")
            and len(oled.buffer) == self.frame_bytes
        ):
            oled.buffer[:] = buf
            return
        # Smaller packs (e.g. song @ 80%): center and clear so edges don't smear.
        if x == 0 and y == 0 and (self.w < ow or self.h < oh):
            x = (ow - self.w) // 2
            y = (oh - self.h) // 2
            if hasattr(oled, "fill"):
                oled.fill(0)
        fb = framebuf.FrameBuffer(buf, self.w, self.h, framebuf.MONO_VLSB)
        oled.blit(fb, x, y)


def _open_path(path):
    names = [path]
    if "/" in path:
        names.append(path.rsplit("/", 1)[-1])
    last = None
    for name in names:
        try:
            return open(name, "rb")
        except OSError as e:
            last = e
    raise OSError("missing olbm %s (tried %s) — run tools/upload_anims_pico.py" % (
        path, names))


def load(anim_id):
    """Load (or reload) one animation into RAM. Unloads the previous one."""
    global _active, _active_id
    if anim_id not in CATALOG:
        raise KeyError("unknown anim %r (have %s)" % (anim_id, ANIM_IDS))
    if _active_id == anim_id and _active is not None:
        return _active
    meta = CATALOG[anim_id]
    f = _open_path(meta["file"])
    try:
        raw = f.read()
    finally:
        f.close()
    if raw[:4] != b"OLBM":
        raise ValueError("bad olbm magic in %s" % meta["file"])
    # Prefer header sizes over catalog (source of truth on device).
    w = int.from_bytes(raw[5:7], "little")
    h = int.from_bytes(raw[7:9], "little")
    n = int.from_bytes(raw[9:11], "little")
    meta = {
        "w": w,
        "h": h,
        "n": n,
        "fps": meta.get("fps", 20.0),
        "file": meta["file"],
    }
    _active = OlbmAnim(anim_id, meta, raw)
    _active_id = anim_id
    return _active


def get(anim_id):
    """Alias for load()."""
    return load(anim_id)


def unload():
    """Drop the cached pack to free RAM."""
    global _active, _active_id, _scratch
    _active = None
    _active_id = None
    _scratch = None


def list_ids():
    return ANIM_IDS


def blit(oled, anim_id, frame_i, x=0, y=0):
    load(anim_id).blit(oled, frame_i, x, y)


def blit_timed(oled, anim_id, t0_ms=None, x=0, y=0):
    """Blit frame for wall-clock time so motion matches FPS (drops frames).

    Returns (frame_index, t0_ms). Pass t0_ms back each call; None starts now.
    """
    anim = load(anim_id)
    now = time.ticks_ms()
    if t0_ms is None:
        t0_ms = now
    fps = int(anim.fps) if anim.fps else 20
    if fps < 1:
        fps = 1
    i = (time.ticks_diff(now, t0_ms) * fps // 1000) % anim.n
    anim.blit(oled, i, x, y)
    return i, t0_ms


class OlbmStream:
    """Seek one MONO_VLSB frame at a time — keeps ~1KB scratch, not the whole pack.

    Use while a .sev is already in RAM (full load of sound.olbm would OOM).
    """

    def __init__(self, anim_id, meta, f, frame_bytes):
        self.id = anim_id
        self.w = int(meta["w"])
        self.h = int(meta["h"])
        self.n = int(meta["n"])
        self.fps = float(meta.get("fps", 20.0))
        self.frame_bytes = int(frame_bytes)
        self._f = f
        self._scratch = None

    def blit(self, oled, frame_i, x=0, y=0):
        i = frame_i % self.n
        self._f.seek(_HDR + i * self.frame_bytes)
        if self._scratch is None or len(self._scratch) != self.frame_bytes:
            self._scratch = bytearray(self.frame_bytes)
        n = self._f.readinto(self._scratch)
        if n != self.frame_bytes:
            raise OSError("short olbm frame read")
        buf = self._scratch
        ow = getattr(oled, "width", self.w)
        oh = getattr(oled, "height", self.h)
        if (
            x == 0
            and y == 0
            and self.w == ow
            and self.h == oh
            and hasattr(oled, "buffer")
            and len(oled.buffer) == self.frame_bytes
        ):
            oled.buffer[:] = buf
            return
        if x == 0 and y == 0 and (self.w < ow or self.h < oh):
            x = (ow - self.w) // 2
            y = (oh - self.h) // 2
            if hasattr(oled, "fill"):
                oled.fill(0)
        fb = framebuf.FrameBuffer(buf, self.w, self.h, framebuf.MONO_VLSB)
        oled.blit(fb, x, y)

    def close(self):
        try:
            self._f.close()
        except Exception:
            pass
        self._scratch = None


def open_stream(anim_id):
    """Open an .olbm for frame-seek playback (does not load the pack into RAM)."""
    if anim_id not in CATALOG:
        raise KeyError("unknown anim %r (have %s)" % (anim_id, ANIM_IDS))
    meta = CATALOG[anim_id]
    return open_stream_path(meta["file"], fps=meta.get("fps", 20.0), anim_id=anim_id)


def open_stream_path(path, fps=20.0, anim_id=None):
    """Stream a flash-only boot pack without adding it to an animation catalog."""
    f = _open_path(path)
    try:
        hdr = f.read(_HDR)
        if len(hdr) < _HDR or hdr[:4] != b"OLBM":
            raise ValueError("bad olbm magic in %s" % path)
        w = int.from_bytes(hdr[5:7], "little")
        h = int.from_bytes(hdr[7:9], "little")
        n = int.from_bytes(hdr[9:11], "little")
        fb = int.from_bytes(hdr[11:15], "little")
        if w < 1 or h < 1 or n < 1 or fb != w * ((h + 7) // 8):
            raise ValueError("bad olbm dimensions in %s" % path)
        meta = {
            "w": w,
            "h": h,
            "n": n,
            "fps": fps,
            "file": path,
        }
        return OlbmStream(anim_id or path, meta, f, fb)
    except Exception:
        try:
            f.close()
        except Exception:
            pass
        raise


def blit_stream_timed(oled, stream, t0_ms=None, x=0, y=0):
    """Wall-clock frame from an open OlbmStream. Returns (frame_index, t0_ms)."""
    now = time.ticks_ms()
    if t0_ms is None:
        t0_ms = now
    fps = int(stream.fps) if stream.fps else 20
    if fps < 1:
        fps = 1
    i = (time.ticks_diff(now, t0_ms) * fps // 1000) % stream.n
    stream.blit(oled, i, x, y)
    return i, t0_ms
