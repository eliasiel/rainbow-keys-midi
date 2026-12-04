#!/usr/bin/env python3
"""Build a .sev-only SD tree + catalog.cat for Pico song mode.

Keeps .mid on your PC; copy the output folder to the card as /sd/songs/.

Usage:
  python tools/deploy_songs.py path/to/songs -o deploy/songs
  python tools/deploy_songs.py path/to/songs -o deploy/songs --prep
  python tools/deploy_songs.py path/to/songs -o deploy/songs --prep --force

Output:
  deploy/songs/catalog.cat
  deploy/songs/my_song.sev
  deploy/songs/my_album/timeline.sev
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
TOOLS = Path(__file__).resolve().parent

import song_engine  # noqa: E402
from song_mode import CATALOG_NAME, CAT_MAGIC, _song_label  # noqa: E402

PICO_SONGS_ROOT = "/sd/songs"
MAX_NAME = 32
MAX_PATH = 64


def collect_sev_units(root: Path) -> list[tuple[Path, str, bool]]:
    """Return [(sev_file, display_name, is_dir), ...]."""
    units: list[tuple[Path, str, bool]] = []
    if not root.is_dir():
        return units
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if child.name.startswith("."):
            continue
        if child.is_dir():
            sev = child / "timeline.sev"
            if sev.is_file():
                units.append((sev, child.name, True))
        elif child.suffix.lower() == ".sev":
            units.append((child, _song_label(child.name), False))
    return units


def _run_prep(src: Path, force: bool) -> int:
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    from prep_song import collect_song_units, is_midi, prepare_one, sev_out_for

    if is_midi(src):
        units = [src]
    else:
        units = collect_song_units(src)
    failed = 0
    for item in units:
        out = sev_out_for(item)
        if out.exists() and not force:
            continue
        if not prepare_one(item):
            failed += 1
    return failed


def write_catalog(out_dir: Path, entries: list[dict]) -> Path:
    entries = sorted(entries, key=lambda e: e["name"].lower())
    buf = bytearray()
    buf += CAT_MAGIC
    buf += int(len(entries)).to_bytes(2, "little")
    buf += b"\x00\x00"
    for e in entries:
        name_b = e["name"].encode("utf-8")[:MAX_NAME]
        path_b = e["sd_path"].encode("utf-8")[:MAX_PATH]
        if len(name_b) > 255 or len(path_b) > 255:
            raise ValueError("catalog entry too long: %r" % e["name"])
        buf.append(len(name_b))
        buf.append(len(path_b))
        buf += name_b
        buf += path_b
        buf.append(1 if e["is_dir"] else 0)
        buf.append(int(e.get("n_parts") or 1) & 0xFF)
        buf += int(e.get("length_ms") or 0).to_bytes(4, "little")
        buf += int(e.get("bpm") or 100).to_bytes(2, "little")
        buf += int(e.get("sev_size") or 0).to_bytes(4, "little")
    cat_path = out_dir / CATALOG_NAME
    cat_path.write_bytes(buf)
    return cat_path


def deploy_tree(
    src: Path,
    out_dir: Path,
    *,
    prep: bool = False,
    force_prep: bool = False,
    clean: bool = True,
) -> tuple[int, int]:
    """Copy .sev-only tree to out_dir. Returns (ok_count, fail_count)."""
    src = src.resolve()
    out_dir = out_dir.resolve()
    if prep:
        fail_prep = _run_prep(src, force_prep)
        if fail_prep:
            print("prep failed for", fail_prep, "song(s)")
    if clean and out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    units = collect_sev_units(src)
    if not units:
        print("no .sev files found under", src)
        print("Run: python tools/prep_song.py", src, "--force")
        return 0, 1

    entries: list[dict] = []
    ok = 0
    fail = 0
    for sev_path, name, is_dir in units:
        meta = song_engine.peek_sev_meta(str(sev_path))
        if meta is None:
            print("SKIP bad sev:", sev_path)
            fail += 1
            continue
        if is_dir:
            dest = out_dir / name / "timeline.sev"
            dest.parent.mkdir(parents=True, exist_ok=True)
            sd_path = "%s/%s" % (PICO_SONGS_ROOT, name)
        else:
            dest = out_dir / ("%s.sev" % name)
            sd_path = "%s/%s.sev" % (PICO_SONGS_ROOT, name)
        shutil.copy2(sev_path, dest)
        kb = meta["size"] // 1024
        print(
            "  %s -> %s  (%d KB, %d parts, %d bpm)"
            % (sev_path.name, dest.relative_to(out_dir), kb, meta["n_parts"], meta["bpm"])
        )
        entries.append({
            "name": name,
            "sd_path": sd_path,
            "is_dir": is_dir,
            "n_parts": meta["n_parts"],
            "length_ms": meta["length_ms"],
            "bpm": meta["bpm"],
            "sev_size": meta["size"],
        })
        ok += 1

    cat = write_catalog(out_dir, entries)
    print("wrote", cat, "entries", len(entries))
    print("")
    print("Copy everything in", out_dir, "to the SD card:")
    print("  /sd/songs/catalog.cat")
    print("  /sd/songs/*.sev  and/or  /sd/songs/*/timeline.sev")
    return ok, fail


def main() -> int:
    ap = argparse.ArgumentParser(description="Deploy .sev-only song tree + catalog.cat")
    ap.add_argument("path", help="Folder of songs (.sev or .mid to prep first)")
    ap.add_argument(
        "-o", "--out", required=True,
        help="Output folder (copy contents to /sd/songs/)",
    )
    ap.add_argument(
        "--prep",
        action="store_true",
        help="Run prep_song on .mid files before deploy",
    )
    ap.add_argument(
        "--force",
        action="store_true",
        help="With --prep, rebuild .sev even if present",
    )
    ap.add_argument(
        "--no-clean",
        action="store_true",
        help="Do not delete output folder before deploy",
    )
    args = ap.parse_args()
    src = Path(args.path)
    if not src.exists():
        print("not found:", src)
        return 1
    ok, fail = deploy_tree(
        src,
        Path(args.out),
        prep=args.prep,
        force_prep=args.force,
        clean=not args.no_clean,
    )
    print("deploy ok=%d fail=%d" % (ok, fail))
    return 1 if fail or ok == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
