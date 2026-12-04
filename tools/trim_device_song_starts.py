"""Trim leading SEV silence on Pico; stream data and retain original backups."""
import os
import struct
import song_mode

backup_root = "/song_start_backups"
if "song_start_backups" not in os.listdir("/"):
    os.mkdir(backup_root)
for label, path, isdir in song_mode.list_songs():
    with open(path, "rb") as f:
        magic, ver, parts, duration, count = struct.unpack("<4sHHII", f.read(16))
        assert magic == b"SEVT" and ver in (2, 3)
        firsts = struct.unpack("<8I", f.read(32))
        cut = None
        for i in range(count):
            ev = f.read(9)
            assert len(ev) == 9
            ms, kind, ch, note, vel, pad = struct.unpack("<IBBBBB", ev)
            if kind == 0 and vel:
                cut = ms
                break
    assert cut is not None
    if cut == 0:
        print("UNCHANGED", label)
        continue
    backup = backup_root + "/" + path.rsplit("/", 1)[-1]
    assert backup.rsplit("/", 1)[-1] not in os.listdir(backup_root), "backup exists"
    temp = path + ".tmp"
    with open(path, "rb") as src, open(temp, "wb") as dst:
        src.read(48)
        dst.write(struct.pack("<4sHHII", magic, ver, parts, duration-cut, count))
        shifted = [v if v == 0xffffffff else max(0, v-cut) for v in firsts]
        dst.write(struct.pack("<8I", *shifted))
        for i in range(count):
            ev = src.read(9)
            ms = struct.unpack("<I", ev[:4])[0]
            dst.write(struct.pack("<I", max(0, ms-cut)))
            dst.write(ev[4:])
        dst.write(src.read(16))  # instrument-kind and tempo metadata
    # Verify every event payload and timestamp before replacing the playable file.
    with open(path, "rb") as src, open(temp, "rb") as dst:
        src.read(48)
        dst.read(48)
        for i in range(count):
            before, after = src.read(9), dst.read(9)
            assert before[4:] == after[4:]
            assert struct.unpack("<I", after[:4])[0] == max(0, struct.unpack("<I", before[:4])[0]-cut)
        assert src.read() == dst.read()
    assert os.stat(path)[6] == os.stat(temp)[6]
    os.rename(path, backup)
    try:
        os.rename(temp, path)
    except Exception:
        os.rename(backup, path)
        raise
    print("TRIMMED", label, cut, "ms; events preserved", count)
print("DONE")
