# Song engine: one packed timeline, pads mute/unmute in sync.
# .sev load keeps a bytearray (no per-event Python tuples) for fast SD load.
#
# Event packing (9 bytes): ms u32 LE, kind, ch, a, b, pad
# kind 0=on 1=off 2=prog 3=cc

import gc
import time

try:
    from config import DEBUG, AUDIO_MASTER_VOL
except ImportError:
    DEBUG = False
    AUDIO_MASTER_VOL = 0x0000

try:
    from midi_parser import TrackStream
except ImportError:
    TrackStream = None


def _dbg(*args):
    if DEBUG:
        print(*args)

MAX_EVENTS = 8000

KIND_ON = 0
KIND_OFF = 1
KIND_PROG = 2
KIND_CC = 3

# Instrument families for pad colors (set at prep time, 8-byte .sev footer)
IK_OTHER = 0
IK_DRUMS = 1
IK_BASS = 2
IK_GUITAR = 3
IK_PIANO = 4
IK_STRINGS = 5
IK_BRASS = 6
IK_SYNTH = 7

# Fixed rainbow by pad index (0–7). Same pad is always the same color.
# Bright — song-mode idle uses ~12% of these values.
SONG_PAD_RGB = (
    (255, 0, 0),      # 0 red
    (255, 191, 0),    # 1 orange
    (127, 255, 0),    # 2 yellow-green
    (0, 255, 63),     # 3 green
    (0, 255, 255),    # 4 cyan
    (0, 63, 255),     # 5 blue
    (127, 0, 255),    # 6 violet
    (255, 0, 191),    # 7 magenta
)

IK_NAMES = (
    "other", "drums", "bass", "guitar", "piano", "strings", "brass", "synth",
)

FROZEN_PAD_RGB = ((0, 110, 255),) * 8


SEV_MAGIC = b"SEVT"
EV_SIZE = 9
HDR_SIZE = 16
FIRST_SIZE = 32  # 8 x u32; 0xFFFFFFFF = none
KINDS_SIZE = 8   # optional footer after events (v1-compatible)
BPM_SIZE = 2     # v3: uint16 LE after kinds (offline prep — no .mid read on Pico)
JOIN_LEAD_MS = 400  # invite blink starts this early before part's first note

# One permanent song buffer, grabbed at boot while the heap is still clean.
# Big bytearrays allocated mid-run fail on a fragmented heap and used to fall
# back to a 12 KB truncated load (song plays ~30 s, then silence).
POOL_SIZE = HDR_SIZE + FIRST_SIZE + MAX_EVENTS * EV_SIZE + KINDS_SIZE + BPM_SIZE
_POOL = None


def set_pool(buf):
    """main.py hands in a bytearray(POOL_SIZE) allocated before other imports."""
    global _POOL
    _POOL = buf


def pool_ready():
    return _POOL is not None


def _parse_midi_events(data, only_track=None, only_channel=None):
    """Return [(abs_ms, kind, ch, a, b), ...] for one MIDI blob."""
    if TrackStream is None or not data or len(data) < 14 or data[0:4] != b"MThd":
        return [], 0
    header_len = (data[4] << 24) | (data[5] << 16) | (data[6] << 8) | data[7]
    num_tracks = (data[10] << 8) | data[11]
    tpb = (data[12] << 8) | data[13]
    if tpb <= 0:
        tpb = 480
    pos = 8 + header_len
    streams = []
    for ti in range(num_tracks):
        if pos + 8 > len(data) or data[pos:pos + 4] != b"MTrk":
            break
        track_len = (
            (data[pos + 4] << 24) | (data[pos + 5] << 16) |
            (data[pos + 6] << 8) | data[pos + 7]
        )
        streams.append((ti, TrackStream(data, pos + 8, pos + 8 + track_len)))
        pos = pos + 8 + track_len

    pending = []
    for i, (ti, stream) in enumerate(streams):
        ev = stream.next_event()
        if ev is not None:
            pending.append((ev, i, ti))

    tempo = 500000
    cur_tick = 0
    total_ms = 0
    # Exact time: fractional ms (in units of 1/(tpb*1000) ms) is carried between
    # intervals and rounded once per event, so dense tracks don't run early.
    acc = 0
    ms_floor = 0
    div = tpb * 1000
    half = div // 2
    out = []
    steps = 0
    while pending and steps < 60000:
        steps += 1
        best_i = 0
        best_tick = pending[0][0][0]
        for i in range(1, len(pending)):
            if pending[i][0][0] < best_tick:
                best_tick = pending[i][0][0]
                best_i = i
        event, stream_i, track_i = pending[best_i]
        tick = event[0]
        dt = tick - cur_tick
        if dt > 0:
            num = acc + dt * tempo
            ms_floor += num // div
            acc = num % div  # fractional ms carried to the next interval
            total_ms = ms_floor + (1 if acc >= half else 0)
        cur_tick = tick
        kind = event[1]

        if kind == "tempo":
            tempo = event[2]
        else:
            want = True
            if only_track is not None and track_i != only_track:
                want = False
            if want and only_channel is not None and kind in ("on", "off", "prog", "cc"):
                if event[2] != only_channel:
                    want = False
            if want:
                if kind == "on":
                    out.append((total_ms, KIND_ON, event[2], event[3], event[4]))
                elif kind == "off":
                    out.append((total_ms, KIND_OFF, event[2], event[3], 0))
                elif kind == "prog":
                    out.append((total_ms, KIND_PROG, event[2], event[3], 0))
                elif kind == "cc":
                    out.append((total_ms, KIND_CC, event[2], event[3], event[4]))

        stream = streams[stream_i][1]
        nxt = stream.next_event()
        if nxt is not None:
            pending[best_i] = (nxt, stream_i, track_i)
        else:
            pending.pop(best_i)

    return out, total_ms


def truncate_events(merged, limit, length_ms):
    """Cut a sorted timeline to <= limit events without leaving notes hanging.

    Any note still sounding at the cut gets a note-off appended at the last kept
    timestamp, and the loop length ends shortly after, so it loops cleanly.
    Returns (events, length_ms).
    """
    cut = limit
    while True:
        kept = merged[:cut]
        held = {}
        for ev in kept:
            ms, kind, ch, a, b, pad = ev
            key = (pad, ch, a)
            if kind == KIND_ON and b > 0:
                held[key] = True
            elif kind == KIND_OFF or (kind == KIND_ON and b == 0):
                held.pop(key, None)
        if cut + len(held) <= limit or cut <= 1:
            break
        cut = limit - len(held)
    last_ms = kept[-1][0] if kept else 0
    for (pad, ch, a) in held:
        kept.append((last_ms, KIND_OFF, ch, a, 0, pad))
    return kept, min(length_ms, last_ms + 1500)


def build_timeline(parts, data_cache):
    """Merge instrument parts into sorted event tuples (host / fallback build)."""
    merged = []
    length_ms = 0
    for pad, part in enumerate(parts[:8]):
        path = part.get("path")
        if not path:
            continue
        data = data_cache.get(path)
        if data is None:
            try:
                with open(path, "rb") as f:
                    data = f.read()
                data_cache[path] = data
            except OSError as e:
                print("song read fail", path, e)
                continue
        evs, dur = _parse_midi_events(
            data,
            only_track=part.get("track"),
            only_channel=part.get("channel"),
        )
        if dur > length_ms:
            length_ms = dur
        for ms, kind, ch, a, b in evs:
            merged.append((ms, kind, ch, a, b, pad))
        print("  build pad", pad, part.get("label"), "events", len(evs))
        gc.collect()

    merged.sort(key=lambda e: e[0])
    if len(merged) > MAX_EVENTS:
        total = len(merged)
        merged, length_ms = truncate_events(merged, MAX_EVENTS, length_ms)
        print("song trim events", total, "->", len(merged))
    print("song timeline events", len(merged), "len_ms", length_ms)
    return merged, length_ms, min(8, len(parts))


def instrument_kind(channel, prog):
    """Map MIDI channel + GM program to a pad color family."""
    if channel == 9:
        return IK_DRUMS
    if prog is None:
        return IK_OTHER
    p = prog & 0x7F
    if p <= 7 or (8 <= p <= 23):
        return IK_PIANO
    if 24 <= p <= 31:
        return IK_GUITAR
    if 32 <= p <= 39:
        return IK_BASS
    if 40 <= p <= 55:
        return IK_STRINGS
    if 56 <= p <= 79:
        return IK_BRASS
    if 80 <= p <= 103:
        return IK_SYNTH
    if 112 <= p <= 119:
        return IK_DRUMS
    return IK_OTHER


def kinds_from_events(events):
    """Infer instrument family per pad from timeline (PC prep / rare build)."""
    kinds = [IK_OTHER] * 8
    progs = [None] * 8
    chans = [None] * 8
    for _ms, kind, ch, a, _b, pad in events:
        if pad < 0 or pad >= 8:
            continue
        if kind == KIND_ON or kind == KIND_PROG or kind == KIND_CC:
            if chans[pad] is None:
                chans[pad] = ch
            if ch == 9:
                kinds[pad] = IK_DRUMS
        if kind == KIND_PROG and progs[pad] is None:
            progs[pad] = a
    for i in range(8):
        if kinds[i] == IK_DRUMS:
            continue
        kinds[i] = instrument_kind(
            chans[i] if chans[i] is not None else 0,
            progs[i],
        )
    return kinds


def _u32(buf, o):
    return buf[o] | (buf[o + 1] << 8) | (buf[o + 2] << 16) | (buf[o + 3] << 24)


def _pack_events(events):
    n = len(events)
    raw = bytearray(n * EV_SIZE)
    o = 0
    for ms, kind, ch, a, b, pad in events:
        raw[o] = ms & 0xFF
        raw[o + 1] = (ms >> 8) & 0xFF
        raw[o + 2] = (ms >> 16) & 0xFF
        raw[o + 3] = (ms >> 24) & 0xFF
        raw[o + 4] = kind & 0xFF
        raw[o + 5] = ch & 0xFF
        raw[o + 6] = a & 0xFF
        raw[o + 7] = b & 0xFF
        raw[o + 8] = pad & 0xFF
        o += EV_SIZE
    return raw


def _first_ms_from_events(events):
    first = [-1] * 8
    for ms, kind, ch, a, b, pad in events:
        if kind == KIND_ON and 0 <= pad < 8 and first[pad] < 0:
            first[pad] = ms
    return first


def _first_ms_from_buf(buf, ev_off, n_events):
    first = [-1] * 8
    need = 8
    o = ev_off
    for _ in range(n_events):
        if need == 0:
            break
        kind = buf[o + 4]
        pad = buf[o + 8]
        if kind == KIND_ON and pad < 8 and first[pad] < 0:
            first[pad] = _u32(buf, o)
            need -= 1
        o += EV_SIZE
    return first


def load_sev(path, max_ms=None, on_read=None):
    """Load .sev into one packed bytearray. Returns dict or None.

    max_ms: if set, load only events in the first max_ms (small RAM preview).
    on_read: optional callback(bytes_read, total) while reading from SD.
    """
    import os

    gc.collect()
    try:
        size = os.stat(path)[6]
    except OSError as e:
        print("sev stat fail", path, e)
        return None

    free0 = gc.mem_free()
    _dbg("sev open", path, "size", size, "free", free0)
    if size < HDR_SIZE:
        return None

    try:
        f = open(path, "rb")
    except OSError as e:
        print("sev open fail", path, e)
        return None

    try:
        hdr = bytearray(HDR_SIZE)
        if f.readinto(hdr) != HDR_SIZE:
            return None
        if hdr[0:4] != SEV_MAGIC:
            return None

        ver = hdr[4] | (hdr[5] << 8)
        n_parts = hdr[6] | (hdr[7] << 8)
        length_ms = _u32(hdr, 8)
        n_events = _u32(hdr, 12)

        if ver in (1, 2, 3):
            ev_off = HDR_SIZE + FIRST_SIZE if ver >= 2 else HDR_SIZE
        else:
            _dbg("sev bad ver", ver)
            return None

        meta_size = KINDS_SIZE + (BPM_SIZE if ver >= 3 else 0)
        file_n_events = n_events
        if max_ms is not None:
            preview_n = 0
            ev = bytearray(EV_SIZE)
            pos = ev_off
            while preview_n < file_n_events and pos + EV_SIZE <= size:
                f.seek(pos)
                if f.readinto(ev) != EV_SIZE:
                    break
                ms = _u32(ev, 0)
                preview_n += 1
                pos += EV_SIZE
                if ms >= max_ms:
                    break
            if preview_n < 1:
                preview_n = min(file_n_events, 48)
            n_events = preview_n
            length_ms = min(length_ms, max_ms)
            _dbg("sev preview", preview_n, "events max_ms", max_ms)
            f.seek(HDR_SIZE)

        need = ev_off + n_events * EV_SIZE
        want = need if max_ms is not None else need + meta_size
        if want > size:
            want = size
        if need > size:
            # Header may claim more events than on disk — clamp to file size
            n_events = (size - ev_off - meta_size) // EV_SIZE
            if n_events < 1:
                n_events = (size - ev_off) // EV_SIZE
            if n_events < 64 and max_ms is None:
                _dbg("sev truncated on disk", "size", size, "need", need)
                return None
            need = ev_off + n_events * EV_SIZE
            want = min(size, need + meta_size)
            _dbg("sev clamp events to", n_events)

        # Try the full file first. Only shrink if the alloc fails (fragmentation).
        gc.collect()
        gc.collect()
        raw = None
        attempts = [want, need]
        if max_ms is None:
            for cut in (12000, 8192):
                evn = (cut - ev_off) // EV_SIZE
                if evn >= 64:
                    attempts.append(ev_off + evn * EV_SIZE)
        for attempt in attempts:
            if attempt < ev_off + EV_SIZE:
                continue
            gc.collect()
            try:
                if _POOL is not None and attempt <= len(_POOL):
                    raw = memoryview(_POOL)[:attempt]  # no allocation, no fragmentation
                else:
                    raw = bytearray(attempt)
                if attempt < want:
                    n_events = (attempt - ev_off) // EV_SIZE
                    need = ev_off + n_events * EV_SIZE
                    print("sev trim alloc", want, "->", attempt, "ev", n_events)
                break
            except MemoryError:
                print("sev alloc fail", attempt, "free", gc.mem_free())
                raw = None
        if raw is None:
            print("sev OOM free", gc.mem_free(), "need", want)
            return None

        # Header already read
        raw[:HDR_SIZE] = hdr
        # Rest of file into buffer (chunked — avoids a second giant alloc)
        mv = memoryview(raw)
        pos = HDR_SIZE
        chunk = 2048
        while pos < len(raw):
            end = pos + chunk
            if end > len(raw):
                end = len(raw)
            n = f.readinto(mv[pos:end])
            if not n:
                break
            pos += n
            if on_read:
                try:
                    on_read(pos, len(raw))
                except Exception:
                    pass

        if pos < len(raw):
            # Premature EOF / read error: the tail of a reused pool buffer would
            # still hold the PREVIOUS song, so never accept it as this one.
            print("sev short read", pos, "of", len(raw))
            try:
                import toy_log
                toy_log.event("song", "short_read", pos, len(raw))
            except Exception:
                pass
            return None

        if len(raw) < need:
            n_events = (len(raw) - ev_off) // EV_SIZE
            need = ev_off + n_events * EV_SIZE

        if max_ms is None and n_events < file_n_events and n_events > 0:
            # Song was cut short (no RAM / damaged file): end the timeline where
            # the events stop so it loops instead of sitting silent.
            last_ms = _u32(raw, ev_off + (n_events - 1) * EV_SIZE)
            length_ms = min(length_ms, last_ms + 1500)
            print("sev TRIMMED", n_events, "of", file_n_events, "free", gc.mem_free())
            try:
                import toy_log
                toy_log.event("song", "trim", n_events, file_n_events, "free", gc.mem_free())
            except Exception:
                pass

        if ver >= 2:
            first_ms = [-1] * 8
            for i in range(8):
                v = _u32(raw, HDR_SIZE + i * 4)
                if v != 0xFFFFFFFF:
                    first_ms[i] = v
        else:
            first_ms = _first_ms_from_buf(raw, ev_off, n_events)

        kinds = [IK_OTHER] * 8
        if len(raw) >= need + KINDS_SIZE:
            for i in range(8):
                k = raw[need + i]
                if k > IK_SYNTH:
                    k = IK_OTHER
                kinds[i] = k

        bpm = 0
        off_bpm = need + KINDS_SIZE
        if ver >= 3 and len(raw) >= off_bpm + BPM_SIZE:
            bpm = raw[off_bpm] | (raw[off_bpm + 1] << 8)
            if bpm < 40 or bpm > 240:
                bpm = 0

        _dbg(
            "sev loaded", path, "ver", ver, "events", n_events,
            "bytes", len(raw), "bpm", bpm, "free", gc.mem_free(),
        )
        return {
            "buf": raw,
            "ev_off": ev_off,
            "n_events": n_events,
            "length_ms": length_ms,
            "n_parts": n_parts,
            "first_ms": first_ms,
            "kinds": kinds,
            "bpm": bpm,
            "ver": ver,
        }
    finally:
        try:
            f.close()
        except Exception:
            pass


def find_sev_path(song_path):
    try:
        import os
        st = os.stat(song_path)
        is_dir = (st[0] & 0x4000) != 0
    except OSError:
        is_dir = False
    if is_dir:
        return song_path + "/timeline.sev"
    low = song_path.lower()
    if low.endswith(".sev"):
        return song_path
    if low.endswith(".mid"):
        return song_path[:-4] + ".sev"
    if low.endswith(".midi"):
        return song_path[:-5] + ".sev"
    return song_path + ".sev"


def _mid_path_near(song_path):
    """Best-effort .mid next to a song path / .sev."""
    if not song_path:
        return None
    low = song_path.lower()
    if low.endswith(".mid") or low.endswith(".midi"):
        return song_path
    if low.endswith(".sev"):
        return song_path[:-4] + ".mid"
    try:
        import os
        st = os.stat(song_path)
        if (st[0] & 0x4000) != 0:
            for name in os.listdir(song_path):
                nl = name.lower()
                if nl.endswith(".mid") or nl.endswith(".midi"):
                    return song_path + "/" + name
    except OSError:
        pass
    return song_path + ".mid" if not low.endswith(".mid") else song_path


def bpm_from_midi(path, default=100):
    """Read first Set Tempo meta from a .mid (microsec/quarter -> BPM)."""
    if not path:
        return default
    try:
        with open(path, "rb") as f:
            data = f.read(2048)  # tempo meta is almost always near the start
    except OSError:
        return default
    i = 0
    n = len(data)
    while i < n - 5:
        if data[i] == 0xFF and data[i + 1] == 0x51 and data[i + 2] == 0x03:
            us = (data[i + 3] << 16) | (data[i + 4] << 8) | data[i + 5]
            if us > 0:
                bpm = int(60000000 / us + 0.5)
                if 40 <= bpm <= 240:
                    return bpm
            i += 6
        else:
            i += 1
    return default


def peek_sev_n_parts(song_path):
    """Read only the .sev header; return n_parts or None if missing/bad."""
    sev = find_sev_path(song_path)
    try:
        with open(sev, "rb") as f:
            hdr = f.read(HDR_SIZE)
    except OSError:
        return None
    if len(hdr) < HDR_SIZE or hdr[0:4] != SEV_MAGIC:
        return None
    n = hdr[6] | (hdr[7] << 8)
    if n < 1:
        n = 1
    if n > 8:
        n = 8
    return n


def peek_sev_meta(path):
    """Read .sev header (+ v3 BPM). path may be song dir, .mid, or .sev."""
    import os

    sev = find_sev_path(path) if not str(path).lower().endswith(".sev") else path
    try:
        size = os.stat(sev)[6]
        with open(sev, "rb") as f:
            hdr = f.read(HDR_SIZE)
    except OSError:
        return None
    if len(hdr) < HDR_SIZE or hdr[0:4] != SEV_MAGIC:
        return None
    ver = hdr[4] | (hdr[5] << 8)
    n_parts = hdr[6] | (hdr[7] << 8)
    if n_parts < 1:
        n_parts = 1
    if n_parts > 8:
        n_parts = 8
    length_ms = _u32(hdr, 8)
    n_events = _u32(hdr, 12)
    bpm = 0
    if ver >= 3:
        ev_off = HDR_SIZE + FIRST_SIZE if ver >= 2 else HDR_SIZE
        off_bpm = ev_off + n_events * EV_SIZE + KINDS_SIZE
        if size >= off_bpm + BPM_SIZE:
            try:
                with open(sev, "rb") as f:
                    f.seek(off_bpm)
                    bb = f.read(2)
                if len(bb) == 2:
                    bpm = bb[0] | (bb[1] << 8)
            except OSError:
                pass
    if bpm < 40 or bpm > 240:
        bpm = 100
    return {
        "sev_path": sev,
        "ver": ver,
        "n_parts": n_parts,
        "length_ms": length_ms,
        "n_events": n_events,
        "bpm": bpm,
        "size": size,
    }


def write_sev_bytes(events, length_ms, n_parts, first_ms=None, ver=3, kinds=None, bpm=100):
    """Build .sev bytes for tools/prep_song.py.

    ver 1: header + packed events (+ optional 8-byte kinds footer)
    ver 2: + first_ms[8] table after header (+ kinds footer)
    ver 3: + BPM uint16 after kinds (Pico never reads .mid)
    """
    if first_ms is None:
        first_ms = _first_ms_from_events(events)
    if kinds is None:
        kinds = kinds_from_events(events)
    bpm = max(40, min(240, int(bpm or 100)))
    raw = bytearray()
    raw += SEV_MAGIC
    raw += int(ver).to_bytes(2, "little")
    raw += int(n_parts).to_bytes(2, "little")
    raw += int(length_ms).to_bytes(4, "little")
    raw += int(len(events)).to_bytes(4, "little")
    if ver >= 2:
        for i in range(8):
            v = first_ms[i] if i < len(first_ms) else -1
            if v is None or v < 0:
                v = 0xFFFFFFFF
            raw += int(v).to_bytes(4, "little")
    raw += _pack_events(events)
    for i in range(8):
        k = kinds[i] if i < len(kinds) else IK_OTHER
        if k is None or k < 0 or k > IK_SYNTH:
            k = IK_OTHER
        raw.append(k & 0xFF)
    if ver >= 3:
        raw += int(bpm).to_bytes(2, "little")
    return raw


class SongEngine:
    """Packed-buffer timeline player. Fast SD load, pads mute/unmute."""

    def __init__(self, vs):
        self.vs = vs
        self.buf = None
        self.ev_off = 0
        self.n_events = 0
        self.length_ms = 0
        self.n_parts = 0
        self.active = [False] * 8
        self.play_start = None
        self.idx = 0
        self._hit_pads = []
        self._channels = [[] for _ in range(8)]
        # Notes each pad currently holds, as (channel << 7) | note. Lets a pad
        # that shares a MIDI channel with another pad be muted without CC123.
        self._held = [set() for _ in range(8)]
        self.source = "none"
        self.debug = DEBUG  # True = SONGDBG prints (adds lag on SoftUSB)
        self.first_ms = [-1] * 8
        self.kinds = [IK_OTHER] * 8
        self.bpm = 100
        self.last_played = 0
        self.last_skipped = 0
        self.last_lag_ms = 0
        self.last_budget_hit = False
        self._dbg_at = 0
        self._dbg_budget_hits = 0
        self._dbg_max_lag = 0
        self._dbg_polls = 0
        self.preview_mode = False
        # Band Builder switches (off for Songs mode; reset by clear()):
        #   loop_exact: wrap on length_ms with no drift and no all-notes-off
        #   setup_fallback: a part joining late still gets its t=0 program/CC
        self.loop_exact = False
        self.setup_fallback = False
        self.loop = True

    def clear(self):
        self.stop_all()
        self.loop_exact = False
        self.setup_fallback = False
        self.loop = True
        self.preview_mode = False
        self.buf = None
        self.ev_off = 0
        self.n_events = 0
        self.length_ms = 0
        self.n_parts = 0
        self.idx = 0
        self.play_start = None
        self.source = "none"
        self.first_ms = [-1] * 8
        self.kinds = [IK_OTHER] * 8
        self.bpm = 100
        self._dbg_budget_hits = 0
        self._dbg_max_lag = 0
        self._dbg_polls = 0

    def load_preview(self, song_path, max_ms=3000):
        """Load first max_ms of .sev and play all parts (browse preview)."""
        self.clear()
        self.preview_mode = True
        sev = find_sev_path(song_path)
        loaded = load_sev(sev, max_ms=max_ms)
        if loaded is None:
            self.preview_mode = False
            return False
        self.buf = loaded["buf"]
        self.ev_off = loaded["ev_off"]
        self.n_events = loaded["n_events"]
        self.length_ms = min(loaded["length_ms"], max_ms)
        self.n_parts = max(1, min(8, loaded["n_parts"]))
        self.first_ms = loaded["first_ms"]
        self.kinds = loaded.get("kinds") or [IK_OTHER] * 8
        self.source = "preview"
        self.bpm = 100  # full load reads real BPM; preview avoids extra SD read
        if self.n_events < 1:
            self.preview_mode = False
            self.buf = None
            return False
        for i in range(self.n_parts):
            self.active[i] = True
        self.play_start = time.ticks_ms()
        self.idx = 0
        return True

    def stop_preview(self):
        if not self.preview_mode:
            return
        self.preview_mode = False
        self.stop_all()
        self.buf = None
        self.n_events = 0
        self.length_ms = 0
        self.source = "none"
        self.play_start = None
        self.idx = 0

    def _ms_at(self, idx):
        o = self.ev_off + idx * EV_SIZE
        b = self.buf
        return b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)

    def _event_at(self, idx):
        o = self.ev_off + idx * EV_SIZE
        b = self.buf
        ms = b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)
        return ms, b[o + 4], b[o + 5], b[o + 6], b[o + 7], b[o + 8]

    def load(self, parts, data_cache, song_path=None, on_progress=None, on_tick=None):
        self.clear()
        self.art_name = song_path or ""
        name = (song_path or "").rsplit("/", 1)[-1].lower()
        self._frozen_rgb = name == "let it go.sev"
        gc.collect()
        t_all = time.ticks_ms()
        _dbg("SONGDBG free before load", gc.mem_free())

        def _tick(frac=None):
            if on_tick:
                try:
                    on_tick(frac)
                except Exception:
                    pass

        def _prog(frac):
            _tick(frac)
            if on_progress:
                try:
                    on_progress(frac)
                except Exception:
                    pass

        _prog(0.1)
        if song_path:
            sev = find_sev_path(song_path)
            _dbg("SONGDBG try sev", sev)
            try:
                loaded = load_sev(
                    sev,
                    on_read=lambda pos, total: _tick(pos / total if total else 0),
                )
            except MemoryError as e:
                print("SONGDBG sev MemoryError", e)
                gc.collect()
                loaded = None
            if loaded is not None:
                _prog(0.85)
                self.buf = loaded["buf"]
                self.ev_off = loaded["ev_off"]
                self.n_events = loaded["n_events"]
                self.length_ms = loaded["length_ms"]
                self.n_parts = max(1, min(8, loaded["n_parts"]))
                self.first_ms = loaded["first_ms"]
                self.kinds = loaded.get("kinds") or [IK_OTHER] * 8
                self.source = "sev"
                bpm = loaded.get("bpm") or 0
                if bpm >= 40:
                    self.bpm = bpm
                else:
                    self.bpm = bpm_from_midi(_mid_path_near(song_path), 100)
                _dbg(
                    "SONGDBG loaded sev events=%d len_ms=%d parts=%d bpm=%d load_ms=%d free=%d"
                    % (
                        self.n_events,
                        self.length_ms,
                        self.n_parts,
                        self.bpm,
                        time.ticks_diff(time.ticks_ms(), t_all),
                        gc.mem_free(),
                    )
                )
                _prog(1.0)
                return True
            print("SONGDBG sev missing", sev)
            try:
                import toy_log
                toy_log.event("song", "sev_miss", sev)
            except Exception:
                pass
            if not DEBUG:
                _prog(1.0)
                return False
            gc.collect()
            _dbg("SONGDBG building from MIDI (DEBUG only)...")
        t0 = time.ticks_ms()
        _prog(0.25)
        try:
            events, length_ms, n_parts = build_timeline(parts, data_cache)
        except MemoryError:
            print("SONGDBG MemoryError building MIDI - run prep_song on PC")
            gc.collect()
            return False
        _prog(0.7)
        self.first_ms = _first_ms_from_events(events)
        self.kinds = kinds_from_events(events)
        self.buf = _pack_events(events)
        self.ev_off = 0
        self.n_events = len(events)
        self.length_ms = length_ms
        self.n_parts = n_parts
        self.source = "build"
        if song_path:
            self.bpm = bpm_from_midi(_mid_path_near(song_path), 100)
        elif parts:
            self.bpm = bpm_from_midi(parts[0].get("path"), 100)
        events = None
        gc.collect()
        _dbg(
            "SONGDBG built events=%d len_ms=%d parts=%d bpm=%d build_ms=%d"
            % (
                self.n_events,
                self.length_ms,
                self.n_parts,
                self.bpm,
                time.ticks_diff(time.ticks_ms(), t0),
            )
        )
        _prog(1.0)
        return self.n_events > 0

    def pad_rgb(self, pad):
        """Song-specific RGB palette; other songs keep the fixed rainbow."""
        palette = FROZEN_PAD_RGB if getattr(self, "_frozen_rgb", False) else SONG_PAD_RGB
        if pad < 0 or pad >= 8:
            return palette[0]
        return palette[pad]

    def any_active(self):
        for a in self.active:
            if a:
                return True
        return False

    def pick_start_pad(self):
        """Pad to auto-arm after count-in: earliest notes; lead wins ties.

        "First sound heard" = lowest first_ms. If two pads start together,
        prefer melody/lead families over bass/drums.
        """
        n = min(8, self.n_parts)
        if n <= 0:
            return 0
        # Lower rank = more "lead-like"
        lead_rank = (
            5,  # other
            7,  # drums
            6,  # bass
            0,  # guitar
            1,  # piano
            4,  # strings
            3,  # brass
            2,  # synth
        )
        best_i = 0
        best_ms = None
        best_rank = 99
        for i in range(n):
            fm = self.first_ms[i] if i < len(self.first_ms) else -1
            if fm < 0:
                continue
            k = self.kinds[i] if i < len(self.kinds) else IK_OTHER
            if k < 0 or k >= len(lead_rank):
                k = IK_OTHER
            rank = lead_rank[k]
            if best_ms is None or fm < best_ms:
                best_ms = fm
                best_i = i
                best_rank = rank
            elif fm == best_ms and rank < best_rank:
                best_i = i
                best_rank = rank
        if best_ms is None:
            # No first_ms table — pick most lead-like part
            for i in range(n):
                k = self.kinds[i] if i < len(self.kinds) else IK_OTHER
                if k < 0 or k >= len(lead_rank):
                    k = IK_OTHER
                rank = lead_rank[k]
                if rank < best_rank:
                    best_rank = rank
                    best_i = i
        return best_i

    def arm_all_parts(self):
        """Start the timeline with every instrument pad on (full mix)."""
        n = min(8, self.n_parts)
        if n < 1:
            return False
        for i in range(n):
            self.set_pad(i, True)
        return True

    def active_count(self):
        n = 0
        for a in self.active:
            if a:
                n += 1
        return n

    def active_mask(self):
        m = 0
        for i, a in enumerate(self.active):
            if a:
                m |= 1 << i
        return m

    def parts_mask(self):
        n = min(8, self.n_parts)
        return (1 << n) - 1 if n else 0

    def _join_lead_ms(self):
        bpm = self.bpm if getattr(self, "bpm", 0) >= 40 else 100
        return max(JOIN_LEAD_MS, min(900, 30000 // bpm))

    def pad_available(self, pad, now=None):
        """True when an inactive part can be joined (timeline first_ms reached)."""
        if pad < 0 or pad >= 8 or pad >= self.n_parts:
            return False
        if self.active[pad]:
            return False
        fm = self.first_ms[pad] if pad < len(self.first_ms) else -1
        lead = self._join_lead_ms()
        if not self.any_active():
            if fm < 0:
                return pad == self.pick_start_pad()
            return fm <= lead
        elapsed = self.elapsed_ms(now)
        if fm < 0:
            return False
        return elapsed + lead >= fm

    def invite_mask(self, now=None):
        """Inactive pads ready to join — pulse in that pad's rainbow color."""
        m = 0
        n = min(8, self.n_parts)
        for i in range(n):
            if self.pad_available(i, now):
                m |= 1 << i
        return m

    def elapsed_ms(self, now=None):
        if self.play_start is None:
            return 0
        if now is None:
            now = time.ticks_ms()
        return max(0, time.ticks_diff(now, self.play_start))

    def _silence_pad(self, pad):
        held = self._held[pad]
        for ch in self._channels[pad]:
            shared = False
            for q in range(8):
                if q != pad and self.active[q] and ch in self._channels[q]:
                    shared = True
                    break
            if shared:
                # Another sounding part uses this channel: CC123 would cut it
                # too, so release only the notes this pad is holding.
                for key in [k for k in held if (k >> 7) == ch]:
                    try:
                        self.vs.midi_note_off(ch, key & 0x7F)
                    except Exception:
                        pass
                continue
            try:
                self.vs.midi_bytes(0xB0 | (ch & 0x0F), 123, 0)
            except Exception:
                pass
        held.clear()
        self._channels[pad] = []

    def _remember(self, pad, ch):
        chs = self._channels[pad]
        if ch not in chs:
            chs.append(ch)

    def stop_all(self):
        for i in range(8):
            if self.active[i]:
                self._silence_pad(i)
            self.active[i] = False
            self._held[i].clear()
        self.play_start = None
        self.idx = 0
        self._hit_pads = []

    def set_pad(self, pad, on):
        if pad < 0 or pad >= 8:
            return False
        if on:
            if not self.any_active():
                self.play_start = time.ticks_ms()
                self.idx = 0
                print("song timeline START")
                # Ensure audible levels at timeline start (after SD / all-notes-off)
                try:
                    self.vs.write_reg(self.vs.REG_VOL, AUDIO_MASTER_VOL)
                except Exception:
                    pass
            self.active[pad] = True
            self._catchup_setup(pad)
            return True
        if self.active[pad]:
            self.active[pad] = False
            self._silence_pad(pad)
        if not self.any_active():
            self.play_start = None
            self.idx = 0
            print("song timeline STOP")
        return True

    def _catchup_setup(self, pad):
        if self.play_start is None or self.buf is None:
            return
        now_ms = self.elapsed_ms()
        start_i = self.idx - 1
        if start_i < 0:
            start_i = 0
        looked = 0
        progs = {}
        ccs = {}  # (channel, controller) -> value; scanning newest-first so first seen wins
        i = start_i
        while i >= 0 and looked < 400:
            ms, kind, ch, a, b, p = self._event_at(i)
            if p == pad and ms <= now_ms:
                if kind == KIND_PROG and ch not in progs:
                    progs[ch] = a
                elif kind == KIND_CC and (ch, a) not in ccs and len(ccs) < 16:
                    ccs[(ch, a)] = b
            i -= 1
            looked += 1
        if self.setup_fallback and not progs:
            # Setup events (program/volume/pan) live at t=0, far behind the
            # 400-event lookback once the song is running: fetch them directly.
            # Scanned oldest-first, so the LAST value per key is the newest; it
            # only fills gaps and never overrides a more recent value found above.
            fprogs = {}
            fccs = {}
            j = 0
            n_ev = self.n_events
            while j < n_ev and j < 160:
                ms, kind, ch, a, b, p = self._event_at(j)
                if ms > 50:
                    break
                if p == pad:
                    if kind == KIND_PROG:
                        fprogs[ch] = a
                    elif kind == KIND_CC:
                        fccs[(ch, a)] = b
                j += 1
            for ch, prog in fprogs.items():
                if ch not in progs:
                    progs[ch] = prog
            for key, val in fccs.items():
                if key not in ccs and len(ccs) < 16:
                    ccs[key] = val
        for ch, prog in progs.items():
            try:
                self.vs.midi_program_change(ch, prog)
                self._remember(pad, ch)
            except Exception:
                pass
        for (ch, a), b in ccs.items():
            try:
                if hasattr(self.vs, "midi_control_change"):
                    self.vs.midi_control_change(ch, a, b)
                self._remember(pad, ch)
            except Exception:
                pass

    def consume_hit_pads(self):
        hits = self._hit_pads
        self._hit_pads = []
        return hits

    def _drain_tail(self):
        """loop_exact: send every remaining note-off/program/CC of active parts."""
        idx = self.idx
        n_ev = self.n_events
        while idx < n_ev:
            ms, kind, ch, a, b, pad = self._event_at(idx)
            idx += 1
            if pad > 7 or not self.active[pad]:
                continue
            try:
                if kind == KIND_OFF or (kind == KIND_ON and b == 0):
                    self.vs.midi_note_off(ch, a)
                    self._held[pad].discard((ch << 7) | a)
                elif kind == KIND_PROG:
                    self.vs.midi_program_change(ch, a)
                elif kind == KIND_CC and hasattr(self.vs, "midi_control_change"):
                    self.vs.midi_control_change(ch, a, b)
            except Exception:
                pass
        self.idx = idx

    def poll(self, budget=64):
        self._hit_pads = []
        self.last_played = 0
        self.last_skipped = 0
        self.last_lag_ms = 0
        self.last_budget_hit = False
        if self.play_start is None or self.buf is None or self.n_events == 0:
            return False
        if not self.any_active():
            return False

        now = time.ticks_ms()
        elapsed = time.ticks_diff(now, self.play_start)
        if elapsed < 0:
            elapsed = 0

        if self.length_ms > 0 and elapsed >= self.length_ms:
            if not self.loop:
                # Boot soundtracks play once. Do not wrap or drain an overdue
                # backlog here: stop sounding notes without an end-of-tune burst.
                self.stop_all()
                return False
            if self.loop_exact:
                # Seamless wrap: finish the tail (note-offs), then advance the
                # clock by exactly one loop so timing never drifts.
                self._drain_tail()
                self.play_start = time.ticks_add(self.play_start, self.length_ms)
                self.idx = 0
                elapsed = time.ticks_diff(now, self.play_start)
                if elapsed < 0 or elapsed >= self.length_ms:
                    self.play_start = now  # long stall: resync instead of racing
                    elapsed = 0
            else:
                for i in range(8):
                    if self.active[i]:
                        self._silence_pad(i)
                self.play_start = now
                self.idx = 0
                elapsed = 0
                print("song loop")

        lag = 0
        if self.idx < self.n_events:
            next_ms = self._ms_at(self.idx)
            if next_ms < elapsed:
                lag = elapsed - next_ms
        self.last_lag_ms = lag
        if lag > self._dbg_max_lag:
            self._dbg_max_lag = lag
        # Behind playhead: burn through events fast, drop late note-ons so
        # audio stays in time (playing a backlog sounds like lag/stutter).
        if lag > 100:
            budget = 400
            drop_on_after = 60
        elif lag > 40:
            budget = 250
            drop_on_after = 80
        else:
            drop_on_after = 120

        n = 0
        skipped = 0
        idx = self.idx
        n_ev = self.n_events

        while idx < n_ev and n < budget:
            ms, kind, ch, a, b, pad = self._event_at(idx)
            if ms > elapsed:
                break
            idx += 1
            if pad > 7 or not self.active[pad]:
                skipped += 1
                continue
            late = elapsed - ms
            try:
                if kind == KIND_ON:
                    if late > drop_on_after:
                        skipped += 1
                    else:
                        self.vs.midi_note_on(ch, a, b)
                        self._remember(pad, ch)
                        if b > 0:
                            self._hit_pads.append(pad)
                            self._held[pad].add((ch << 7) | a)
                        else:
                            self._held[pad].discard((ch << 7) | a)
                        n += 1
                elif kind == KIND_OFF:
                    self.vs.midi_note_off(ch, a)
                    self._held[pad].discard((ch << 7) | a)
                    self._remember(pad, ch)
                    n += 1
                elif kind == KIND_PROG:
                    self.vs.midi_program_change(ch, a)
                    self._remember(pad, ch)
                    n += 1
                elif kind == KIND_CC:
                    if hasattr(self.vs, "midi_control_change"):
                        self.vs.midi_control_change(ch, a, b)
                    self._remember(pad, ch)
                    n += 1
            except Exception as e:
                if self.debug:
                    print("SONGDBG midi err", e)
                n += 1

        self.idx = idx
        self.last_played = n
        self.last_skipped = skipped
        if idx < n_ev and self._ms_at(idx) <= elapsed:
            self.last_budget_hit = True
            self._dbg_budget_hits += 1

        self._dbg_polls += 1
        if self.debug and time.ticks_diff(now, self._dbg_at) >= 1000:
            self._dbg_at = now
            print(
                "SONGDBG t=%d idx=%d/%d act=%d lag=%d maxlag=%d "
                "play=%d skip=%d budhit=%d src=%s"
                % (
                    elapsed,
                    self.idx,
                    n_ev,
                    self.active_count(),
                    self.last_lag_ms,
                    self._dbg_max_lag,
                    self.last_played,
                    self.last_skipped,
                    self._dbg_budget_hits,
                    self.source,
                )
            )
            self._dbg_max_lag = 0
            self._dbg_budget_hits = 0
        return True
