"""Apply a bounded velocity boost to quiet songs; preserve all other SEV bytes."""
import os
import struct
import song_mode
ROOT="/song_velocity_backups"
if ROOT[1:] not in os.listdir("/"):
    os.mkdir(ROOT)
for label,path,isdir in song_mode.list_songs():
    hist=[0]*128
    with open(path,"rb") as f:
        header=f.read(48)
        magic,ver,parts,duration,n=struct.unpack("<4sHHII",header[:16])
        assert magic==b"SEVT" and ver in (2,3)
        for _ in range(n):
            ev=f.read(9)
            assert len(ev)==9
            if ev[4]==0 and ev[7]>0:
                hist[ev[7]]+=1
    total=sum(hist)
    assert total
    acc=0
    for p90 in range(1,128):
        acc+=hist[p90]
        if acc>=(total*9+9)//10:
            break
    if p90>=110:
        print("UNCHANGED",label)
        continue
    # Integer rational gain: min(1.25, 110/p90).
    num,den=(5,4) if 110*4>p90*5 else (110,p90)
    basename=path.rsplit("/",1)[-1]
    backup=ROOT+"/"+basename
    assert basename not in os.listdir(ROOT), "existing backup: stop to prevent double boost"
    temp=path+".volume_tmp"
    changed=clipped=0
    with open(path,"rb") as src,open(temp,"wb") as dst:
        dst.write(src.read(48))
        for _ in range(n):
            ev=bytearray(src.read(9))
            if ev[4]==0 and ev[7]>0:
                value=(ev[7]*num+den//2)//den
                if value>127: clipped+=1
                value=min(127,value)
                if value!=ev[7]: changed+=1
                ev[7]=value
            dst.write(ev)
        dst.write(src.read())
    # Compare every byte, allowing only the calculated note-on velocity change.
    with open(path,"rb") as src,open(temp,"rb") as dst:
        assert src.read(48)==dst.read(48)
        for _ in range(n):
            before,after=src.read(9),dst.read(9)
            assert before[:7]==after[:7] and before[8:]==after[8:]
            expected=before[7]
            if before[4]==0 and expected>0:
                expected=min(127,(expected*num+den//2)//den)
            assert after[7]==expected
        assert src.read()==dst.read()
    assert os.stat(path)[6]==os.stat(temp)[6]
    os.rename(path,backup)
    try:
        os.rename(temp,path)
    except Exception:
        os.rename(backup,path)
        raise
    print("BOOSTED",label,"gain",num/den,"notes",changed,"clipped",clipped)
print("PASS velocities verified; timings, note-offs, setup, and metadata preserved")
