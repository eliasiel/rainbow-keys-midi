from pathlib import Path
from collections import defaultdict,deque
import struct
p=Path("assets/songs/Pull Me Under.sev")
data=p.read_bytes()
magic,ver,parts,duration,count=struct.unpack_from("<4sHHII",data)
events=[struct.unpack_from("<IBBBBB",data,48+i*9) for i in range(count)]
controls=sum(e[1] not in (0,1) for e in events)
budget=(8000-controls-16)//2
by_pad=defaultdict(list)
for i,e in enumerate(events):
 if e[1]==0 and e[4]>0: by_pad[e[5]].append(i)
total=sum(map(len,by_pad.values()))
selected=set()
for pad,ids in by_pad.items():
 quota=max(1,len(ids)*budget//total)
 # Spread retained notes across the entire part, including its first onset.
 for k in range(quota):
  selected.add(ids[k*len(ids)//quota])
held=defaultdict(deque)
out=[]
for i,e in enumerate(events):
 ms,kind,ch,note,vel,pad=e
 key=(ch,note,pad)
 if kind==0 and vel:
  keep=i in selected
  held[key].append(keep)
 elif kind==1 or (kind==0 and not vel):
  keep=held[key].popleft() if held[key] else False
 else: keep=True
 if keep: out.append(e)
for (ch,note,pad),q in held.items():
 for keep in q:
  if keep: out.append((duration,1,ch,note,0,pad))
out.sort(key=lambda e:e[0])
cut=min(e[0] for e in out if e[1]==0 and e[4])
out=[(max(0,e[0]-cut),)+e[1:] for e in out]
duration-=cut
first=[0xffffffff]*8
for e in out:
 if e[1]==0 and e[4]: first[e[5]]=min(first[e[5]],e[0])
assert all(x!=0xffffffff for x in first)
assert len(out)<=8000
raw=struct.pack("<4sHHII8I",magic,ver,parts,duration,len(out),*first)
raw+=b"".join(struct.pack("<IBBBBB",*e) for e in out)
raw+=data[48+count*9:48+count*9+10]
assert len(raw)<=72058
dest=Path("assets/songs/Pull Me Under Compact.sev")
dest.write_bytes(raw)
print("COMPACT",len(out),"events",len(raw),"bytes",duration,"ms; trimmed",cut,"ms")
