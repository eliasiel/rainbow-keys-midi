import os, struct
import song_mode
for label,path,isdir in song_mode.list_songs():
    with open(path,"rb") as f:
        hdr=f.read(16)
        magic,ver,parts,duration,count=struct.unpack("<4sHHII",hdr)
        assert magic==b"SEVT" and ver in (2,3)
        f.read(32)
        first=None
        for i in range(count):
            ev=f.read(9)
            assert len(ev)==9
            ms,kind,ch,note,vel,pad=struct.unpack("<IBBBBB",ev)
            if kind==0 and vel>0:
                first=ms
                break
        print(label, "leading_ms", first, "length_ms", duration)
