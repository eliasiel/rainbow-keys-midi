# List /songs on Pico flash (no SD).
import os

print("SONGS_ON_FLASH test")
try:
    from config import SONGS_ROOT, SONGS_ON_FLASH
    print("root", SONGS_ROOT, "flash", SONGS_ON_FLASH)
except ImportError:
    SONGS_ROOT = "/songs"
    print("no config, using", SONGS_ROOT)

try:
    names = os.listdir(SONGS_ROOT)
except OSError as e:
    print("FAIL list", SONGS_ROOT, e)
    raise SystemExit

sevs = [n for n in names if n.lower().endswith(".sev")]
print("entries", len(names), "sev", len(sevs))
for n in sorted(sevs):
    try:
        sz = os.stat(SONGS_ROOT + "/" + n)[6]
    except OSError:
        sz = -1
    print(" ", n, sz)

from song_mode import list_songs
songs = list_songs()
print("list_songs", len(songs))
for label, path, _d in songs[:8]:
    print(" ", label, path)
print("PASS" if songs else "FAIL — empty list")
