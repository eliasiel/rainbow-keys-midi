#!/usr/bin/env python3
"""Preprocess song MIDI into flat .sev timelines for Pico song mode.

Usage:
  python tools/prep_song.py path/to/song.mid
  python tools/prep_song.py path/to/songs_folder
  python tools/prep_song.py path/to/songs_folder --force

Folder mode prepares every song unit that is missing a .sev:
  - loose song.mid  -> song.sev
  - song_folder/    -> song_folder/timeline.sev  (folder contains MIDI)

Existing .sev files are skipped unless --force is set.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
TOOLS = Path(__file__).resolve().parent

import song_mode  # noqa: E402
import song_engine  # noqa: E402


def write_sev(path: Path, events, length_ms: int, n_parts: int, ver: int = 3, bpm: int = 100) -> None:
    kinds = song_engine.kinds_from_events(events)
    raw = song_engine.write_sev_bytes(
        events, length_ms, n_parts, ver=ver, kinds=kinds, bpm=bpm,
    )
    path.write_bytes(raw)
    labels = ",".join(
        song_engine.IK_NAMES[k] if k < len(song_engine.IK_NAMES) else "?"
        for k in kinds[:n_parts]
    )
    print(
        "wrote", path, "bytes", len(raw),
        "events", len(events), "len_ms", length_ms, "ver", ver,
        "bpm", bpm, "kinds", labels,
    )


def is_midi(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in (".mid", ".midi")


def sev_out_for(src: Path) -> Path:
    if src.is_dir():
        return src / "timeline.sev"
    return src.with_suffix(".sev")


def _vlq(d: bytes, p: int):
    v = 0
    while True:
        b = d[p]
        p += 1
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            return v, p


def midi_end_ms(path) -> int:
    """Length of the MIDI in ms up to its end-of-track marker (tempo-map aware).

    The last note-off is usually a little before the real end of the last bar.
    Loop arrangements must wrap on the bar line, not on the last note-off.
    """
    d = Path(path).read_bytes()
    if d[0:4] != b"MThd":
        return 0
    ntr = (d[10] << 8) | d[11]
    div = (d[12] << 8) | d[13]
    if div & 0x8000:  # SMPTE time — not used by our packs
        return 0
    p = 8 + ((d[4] << 24) | (d[5] << 16) | (d[6] << 8) | d[7])
    tempos = []
    end_tick = 0
    for _ in range(ntr):
        if d[p:p + 4] != b"MTrk":
            break
        ln = int.from_bytes(d[p + 4:p + 8], "big")
        q, end = p + 8, p + 8 + ln
        tick = 0
        run = 0
        while q < end:
            dt, q = _vlq(d, q)
            tick += dt
            st = d[q]
            if st == 0xFF:
                typ = d[q + 1]
                l, q2 = _vlq(d, q + 2)
                if typ == 0x51 and l == 3:
                    tempos.append((tick, int.from_bytes(d[q2:q2 + 3], "big")))
                elif typ == 0x2F:
                    end_tick = max(end_tick, tick)
                q = q2 + l
                continue
            if st in (0xF0, 0xF7):
                l, q = _vlq(d, q + 1)
                q += l
                continue
            if st >= 0x80:
                run = st
                q += 1
            else:
                st = run
            q += 1 if (st & 0xF0) in (0xC0, 0xD0) else 2
        p = end
    tempos.sort(key=lambda x: x[0])  # stable: later file order wins on ties
    if not tempos or tempos[0][0] > 0:
        tempos.insert(0, (0, 500000))  # MIDI default 120 BPM until first tempo event
    ms = 0.0
    last_tick, last_tempo = 0, tempos[0][1]
    for t, tempo in tempos:
        if t > end_tick:
            break
        ms += (t - last_tick) * last_tempo / (div * 1000.0)
        last_tick, last_tempo = t, tempo
    ms += (end_tick - last_tick) * last_tempo / (div * 1000.0)
    return int(round(ms))


def prepare_one(src: Path, loop_end: bool = False) -> bool:
    """Build .sev for one MIDI file or song folder. Returns True on success."""
    sp = str(src.resolve()).replace("\\", "/")
    parts = song_mode.load_song_instruments(sp, prefer_sev=False)
    if not parts and is_midi(src):
        parts = song_mode._parts_from_one_midi(sp)
    if not parts:
        print("SKIP no instruments:", src)
        return False

    cache = {}
    events, length_ms, n_parts = song_engine.build_timeline(parts, cache)
    if not events:
        print("SKIP no events:", src)
        return False

    mid_path = parts[0]["path"] if parts else str(src)
    bpm = song_engine.bpm_from_midi(mid_path, 100)
    if loop_end:
        end_ms = midi_end_ms(mid_path)
        if end_ms >= length_ms:
            print("loop-end: length_ms %d -> %d (MIDI end-of-track)" % (length_ms, end_ms))
            length_ms = end_ms
    write_sev(sev_out_for(src), events, length_ms, n_parts, bpm=bpm)
    return True


def collect_song_units(root: Path) -> list[Path]:
    """Songs under root: each .mid and each subfolder that contains MIDI."""
    units: list[Path] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if child.name.startswith("."):
            continue
        if is_midi(child):
            units.append(child)
            continue
        if child.is_dir():
            try:
                has_mid = any(is_midi(p) for p in child.iterdir())
            except OSError:
                has_mid = False
            if has_mid:
                units.append(child)
    return units


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Preprocess song MIDI for Pico song mode (.sev)"
    )
    ap.add_argument("path", help="MIDI file, or folder of songs")
    ap.add_argument(
        "--force",
        action="store_true",
        help="Rebuild .sev even if it already exists",
    )
    ap.add_argument(
        "--loop-end",
        action="store_true",
        help="Loop length = MIDI end-of-track (bar-exact) instead of last note-off. "
             "Use for looping arrangements (Band Builder packs).",
    )
    ap.add_argument(
        "--deploy",
        metavar="OUT",
        help="After prep, write .sev-only tree + catalog.cat to OUT",
    )
    args = ap.parse_args()
    src = Path(args.path)
    if not src.exists():
        print("not found:", src)
        return 1

    if is_midi(src):
        units = [src]
    elif src.is_dir():
        units = collect_song_units(src)
        if not units:
            print("no MIDI found in", src)
            return 1
    else:
        print("not a MIDI or folder:", src)
        return 1

    done = 0
    skipped = 0
    failed = 0
    for item in units:
        out = sev_out_for(item)
        if out.exists() and not args.force:
            print("OK already has", out.name, "->", item.name)
            skipped += 1
            continue
        print("---", item)
        if prepare_one(item, loop_end=args.loop_end):
            done += 1
        else:
            failed += 1

    print("done=%d skipped=%d failed=%d" % (done, skipped, failed))
    if args.deploy:
        if str(TOOLS) not in sys.path:
            sys.path.insert(0, str(TOOLS))
        from deploy_songs import deploy_tree

        print("--- deploy", args.deploy)
        dok, dfail = deploy_tree(
            src if src.is_dir() else src.parent,
            Path(args.deploy),
            prep=False,
            clean=True,
        )
        if dfail or dok == 0:
            return 1
    elif done:
        print("Copy .sev to SD, or run:")
        print("  python tools/deploy_songs.py", src, "-o deploy/songs")
        print("Re-run with --force after upgrading prep_song (writes v3 + embedded BPM).")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
