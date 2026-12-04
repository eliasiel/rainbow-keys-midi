import song_engine, toy_ui, toy_song_art, song_mode, framebuf
from toy_const import MODE_SONG
class Synth:
    def midi_bytes(self,*a): pass
    def midi_note_off(self,*a): pass
    def midi_control_change(self,*a): pass
class Pads:
    def __init__(self): self.colors={}
    def get_num_pads(self): return 16
    def illuminate(self,i,*rgb): self.colors[i]=rgb
    def update(self): pass

song_engine.set_pool(bytearray(song_engine.POOL_SIZE))
e=song_engine.SongEngine(Synth())
assert e.load([],{},song_path="/songs/Pull Me Under.sev")
assert e.n_events==7975 and e.n_parts==8 and e.length_ms==494407
assert isinstance(e.buf,memoryview)
assert min(t for t in e.first_ms if t>=0)==0
buf=bytearray(1024)
fb=framebuf.FrameBuffer(buf,128,64,framebuf.MONO_VLSB)
assert toy_song_art.paint(fb,"Pull Me Under")
with open("/song_art/pull_me_under.bin","rb") as f:
    assert bytes(buf)==f.read()
assert any(label=="Pull Me Under" for label,path,isdir in song_mode.list_songs())
print("PASS song loads in reserved buffer, 8 parts, immediate start, cover renders, song listed")
