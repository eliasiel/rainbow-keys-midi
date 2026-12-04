import toy_ui
from toy_const import MODE_SONG
class Pads:
    def __init__(self): self.colors={}
    def get_num_pads(self): return 16
    def illuminate(self,i,*rgb): self.colors[i]=rgb
    def update(self): pass
class Engine:
    bpm=120
    _frozen_rgb=True
    def pad_rgb(self,i): return (0,110,255)
p=Pads()
e=Engine()
for browse,recorded,sounding,invite in ((False,255,255,0),(False,0,0,255),(True,0,0,0)):
    toy_ui.draw_pad_leds(p,MODE_SONG,recorded,sounding,invite_mask=invite,song_engine=e,song_browse=browse)
    assert all(p.colors[i]==(0,0,0) for i in (0,1,2,3,12,13,14,15))
    assert any(p.colors[i]!=(0,0,0) for i in range(4,12))
for part in range(8):
    toy_ui.draw_pad_leds(p,MODE_SONG,1<<part,1<<part,song_engine=e)
    assert p.colors[part+4]==(0,110,255)
    assert sum(c!=(0,0,0) for c in p.colors.values())==1
print("PASS middle-row browse, invite, and all eight instrument mappings")
