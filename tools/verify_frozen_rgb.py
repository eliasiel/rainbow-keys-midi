import song_engine, toy_ui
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
assert e.load([],{},song_path="/songs/Let It Go.sev")
p=Pads()
for recorded,sounding,invite in ((0,0,255),(255,255,0)):
    toy_ui.draw_pad_leds(p,MODE_SONG,recorded,sounding,invite_mask=invite,now_ms=0,song_engine=e)
    assert all(p.colors[i]==(0,110,255) for i in range(8)),p.colors
print("PASS Let It Go active flashes and invitation lights are blue")
