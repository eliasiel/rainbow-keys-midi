# Song mode helpers for kid_midi_toy
# Flash: /songs/*.sev   SD: /sd/songs/*.sev  (config.SONGS_ROOT)
# Prefer catalog.cat (built by tools/deploy_songs.py) — one read for the list.

import os

try:
    from config import SONGS_ROOT
except ImportError:
    SONGS_ROOT = "/sd/songs"
CATALOG_NAME = "catalog.cat"
CAT_MAGIC = b"CAT1"
PREVIEW_MS = 3000  # full-mix snippet while browsing song list


def _is_dir(path):
    try:
        return (os.stat(path)[0] & 0x4000) != 0
    except OSError:
        return False


def _is_mid(name):
    low = name.lower()
    return low.endswith(".mid") or low.endswith(".midi")


def _is_sev(name):
    return name.lower().endswith(".sev")


def _basename(path):
    if "/" in path:
        return path.rsplit("/", 1)[-1]
    return path


def _song_label(name):
    low = name.lower()
    if low.endswith(".mid"):
        return name[:-4]
    if low.endswith(".midi"):
        return name[:-5]
    if low.endswith(".sev"):
        return name[:-4]
    return name


def _u16(buf, off):
    return buf[off] | (buf[off + 1] << 8)


def _u32(buf, off):
    return (
        buf[off]
        | (buf[off + 1] << 8)
        | (buf[off + 2] << 16)
        | (buf[off + 3] << 24)
    )


def _dec_str(buf, off, ln):
    if ln <= 0:
        return ""
    return bytes(buf[off : off + ln]).decode("utf-8", "ignore")


def load_catalog(root=SONGS_ROOT):
    """Load song list from catalog.cat. Returns list or None if missing/bad."""
    path = root + "/" + CATALOG_NAME
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if len(data) < 8 or data[0:4] != CAT_MAGIC:
        return None
    n = _u16(data, 4)
    pos = 8
    out = []
    for _ in range(n):
        if pos + 2 > len(data):
            break
        name_len = data[pos]
        path_len = data[pos + 1]
        pos += 2
        need = name_len + path_len + 8
        if pos + need > len(data):
            break
        name = _dec_str(data, pos, name_len)
        pos += name_len
        full = _dec_str(data, pos, path_len)
        pos += path_len
        is_dir = bool(data[pos])
        pos += 1
        # n_parts = data[pos]; pos += 1  — reserved for future UI
        pos += 1
        pos += 4  # length_ms u32
        pos += 2  # bpm u16
        pos += 4  # sev_size u32
        out.append((name, full, is_dir))
    if not out and n > 0:
        return None
    print("catalog", len(out), "songs")
    return out


def _list_songs_scan(root=SONGS_ROOT):
    """Scan /sd/songs — .sev files and folders with timeline.sev only."""
    try:
        names = os.listdir(root)
    except OSError:
        return []
    dirs = []
    sevs = []
    for name in names:
        if name.startswith(".") or name == CATALOG_NAME:
            continue
        full = root + "/" + name
        if _is_dir(full):
            sev = full + "/timeline.sev"
            try:
                os.stat(sev)
                dirs.append((_song_label(name), full, True))
            except OSError:
                pass
        elif _is_sev(name):
            sevs.append((_song_label(name), full, False))
    dirs.sort(key=lambda x: x[0].lower())
    sevs.sort(key=lambda x: x[0].lower())
    return dirs + sevs


def list_songs(root=SONGS_ROOT):
    """Return [(label, fullpath, is_dir), ...] under /sd/songs."""
    cat = load_catalog(root)
    if cat is not None:
        return cat
    return _list_songs_scan(root)


def _list_mids_in(path):
    try:
        names = os.listdir(path)
    except OSError:
        return []
    mids = []
    for name in names:
        if _is_mid(name):
            mids.append(path + "/" + name)
    mids.sort(key=lambda p: p.lower())
    return mids


def preview_midi_path(path):
    """Pick one .mid for a full-mix browse preview (all tracks, no pad split)."""
    if _is_mid(_basename(path)):
        return path
    if not _is_dir(path):
        return None
    mids = _list_mids_in(path)
    if not mids:
        return None
    if len(mids) == 1:
        return mids[0]
    # Multi-file folders: largest file is usually the mixed export
    best = mids[0]
    best_sz = -1
    for p in mids:
        try:
            sz = os.stat(p)[6]
        except OSError:
            sz = 0
        if sz > best_sz:
            best_sz = sz
            best = p
    return best


def _analyze_midi(path):
    """Return list of {idx, notes, channels} per track (channels = list of ch)."""
    try:
        from midi_parser import TrackStream
    except ImportError:
        return []
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return []
    if len(data) < 14 or data[0:4] != b"MThd":
        return []

    header_len = (data[4] << 24) | (data[5] << 16) | (data[6] << 8) | data[7]
    num_tracks = (data[10] << 8) | data[11]
    pos = 8 + header_len
    out = []
    for ti in range(num_tracks):
        if pos + 8 > len(data) or data[pos:pos + 4] != b"MTrk":
            break
        track_len = (
            (data[pos + 4] << 24) | (data[pos + 5] << 16) |
            (data[pos + 6] << 8) | data[pos + 7]
        )
        start = pos + 8
        end = start + track_len
        pos = end

        notes = 0
        chans = []
        stream = TrackStream(data, start, end)
        # Cap scan so huge files do not stall the UI
        for _ in range(8000):
            ev = stream.next_event()
            if ev is None:
                break
            kind = ev[1]
            if kind == "on":
                notes += 1
                ch = ev[2]
                if ch not in chans:
                    chans.append(ch)
            elif kind in ("prog", "cc") and len(ev) > 2:
                ch = ev[2]
                if ch not in chans:
                    chans.append(ch)
        out.append({"idx": ti, "notes": notes, "channels": chans})
    return out


def _parts_from_one_midi(path):
    """Split one MIDI into up to 8 instrument parts (track or channel)."""
    tracks = _analyze_midi(path)
    note_tracks = [t for t in tracks if t["notes"] > 0]
    print("song split", _basename(path), "tracks_with_notes", len(note_tracks))

    # Multi-track song: each sounding track = one pad
    if len(note_tracks) > 1:
        parts = []
        for t in note_tracks[:8]:
            parts.append({
                "path": path,
                "track": t["idx"],
                "channel": None,
                "label": "T%d" % t["idx"],
            })
            print("  pad part track", t["idx"], "notes", t["notes"], "ch", t["channels"])
        return parts

    # Single track (or type-0 style): split by MIDI channel
    chans = []
    for t in note_tracks:
        for c in t["channels"]:
            if c not in chans:
                chans.append(c)
    chans.sort()
    if len(chans) > 1:
        parts = []
        for c in chans[:8]:
            parts.append({
                "path": path,
                "track": None,
                "channel": c,
                "label": "Ch%d" % (c + 1),
            })
            print("  pad part channel", c)
        return parts

    # Fallback: whole file on pad 0
    return [{
        "path": path,
        "track": None,
        "channel": None,
        "label": _basename(path)[:8],
    }]


def song_parts_from_engine(path, engine):
    """Pad part dicts from loaded .sev (kinds + n_parts) — no SD/MIDI read."""
    if engine is None or engine.n_parts < 1:
        return []
    try:
        from song_engine import IK_NAMES
    except ImportError:
        IK_NAMES = ("?",)
    parts = []
    kinds = engine.kinds or []
    for i in range(engine.n_parts):
        k = kinds[i] if i < len(kinds) else 0
        if k < len(IK_NAMES):
            label = IK_NAMES[k][:8]
        else:
            label = "P%d" % (i + 1)
        parts.append({
            "path": path,
            "track": None,
            "channel": None,
            "label": label,
        })
    return parts


def load_song_parts(path):
    """Backward-compatible: return list of .mid paths (whole files only)."""
    parts = load_song_instruments(path)
    return [p["path"] for p in parts]


def _parts_from_sev(path):
    """If a .sev exists, skip MIDI scan — pads come from the header."""
    try:
        from song_engine import peek_sev_n_parts
    except ImportError:
        return None
    n = peek_sev_n_parts(path)
    if n is None:
        return None
    # Path is only used if .sev is missing later; keep a usable midi path.
    mid_path = path
    if _is_dir(path):
        mids = _list_mids_in(path)
        if mids:
            mid_path = mids[0]
    parts = []
    for i in range(n):
        parts.append({
            "path": mid_path,
            "track": None,
            "channel": None,
            "label": "P%d" % (i + 1),
        })
    print("song parts from sev n=", n)
    return parts


def load_song_instruments(path, prefer_sev=True):
    """Return up to 8 instrument parts for pads 0-7.

    Each part is a dict:
      path, track (int|None), channel (int|None), label

    prefer_sev: use .sev header when present (fast on Pico). Set False
    when rebuilding a .sev on the host (tools/prep_song.py).
    """
    if prefer_sev:
        sev_parts = _parts_from_sev(path)
        if sev_parts:
            return sev_parts

    if _is_dir(path):
        mids = _list_mids_in(path)
        if not mids:
            return []
        if len(mids) == 1:
            return _parts_from_one_midi(mids[0])
        # Several files = one instrument file per pad
        parts = []
        for p in mids[:8]:
            parts.append({
                "path": p,
                "track": None,
                "channel": None,
                "label": _basename(p)[:8],
            })
            print("  pad part file", _basename(p))
        return parts

    if _is_mid(path) or (len(path) > 4 and path.lower().endswith(".mid")):
        return _parts_from_one_midi(path)
    if path.lower().endswith(".sev"):
        return _parts_from_sev(path) or []
    return []


def short(text, width=15):
    if len(text) <= width:
        return text
    return text[: width - 1] + ">"
