"""Build a full-length, bounded-memory Let It Go arrangement."""
from pathlib import Path
from collections import defaultdict, deque
import struct
src = Path("assets/songs/Let_It_Go_Orchestra_FULL.sev")
dst = Path("assets/songs/Let It Go.sev")
data = src.read_bytes()
magic, ver, parts, duration, count = struct.unpack_from("<4sHHII", data)
assert (magic, ver, parts) == (b"SEVT", 3, 8)
events = [struct.unpack_from("<IBBBBB", data, 48+i*9) for i in range(count)]
# Retain one voice per 10 ms onset/channel/part; prefer loud, high notes.
groups = defaultdict(list)
for i, (ms, kind, ch, note, velocity, pad) in enumerate(events):
    if kind == 0 and velocity:
        groups[(ms//10, ch, pad)].append(i)
selected = {max(ids, key=lambda i: (events[i][4], events[i][3])) for ids in groups.values()}
held = defaultdict(deque)
out = []
for i, ev in enumerate(events):
    ms, kind, ch, note, velocity, pad = ev
    key = (ch, note, pad)
    if kind == 0 and velocity:
        keep = i in selected
        held[key].append(keep)
    elif kind == 1 or (kind == 0 and not velocity):
        assert held[key], ("unpaired note off", ev)
        keep = held[key].popleft()
    else:
        keep = True
    if keep:
        out.append(ev)
assert not any(held.values()), "unreleased source notes"
assert len(out) <= 8000
first = [0xffffffff]*8
for ms, kind, ch, note, velocity, pad in out:
    if kind == 0 and velocity:
        first[pad] = min(first[pad], ms)
assert all(t != 0xffffffff for t in first)
raw = struct.pack("<4sHHII8I", magic, ver, parts, duration, len(out), *first)
raw += b"".join(struct.pack("<IBBBBB", *e) for e in out)
raw += data[48+count*9:48+count*9+10]
assert len(raw) <= 72058
dst.write_bytes(raw)
print(dst, len(out), "events", len(raw), "bytes", duration, "ms; all 8 parts; paired notes")
