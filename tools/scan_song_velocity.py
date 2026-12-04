import struct
import song_mode
for label,path,isdir in song_mode.list_songs():
    hist=[0]*128
    with open(path,"rb") as f:
        magic,ver,parts,duration,n=struct.unpack("<4sHHII",f.read(16))
        assert magic==b"SEVT" and ver in (2,3)
        f.read(32)
        for _ in range(n):
            ev=f.read(9)
            assert len(ev)==9
            if ev[4]==0 and ev[7]>0:
                hist[ev[7]]+=1
    total=sum(hist)
    target=(total*9+9)//10
    acc=0
    p90=127
    for v in range(1,128):
        acc+=hist[v]
        if acc>=target:
            p90=v
            break
    gain=min(1.25,max(1.0,110/p90))
    print(label,"notes",total,"p90",p90,"gain",round(gain,3))
