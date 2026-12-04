import framebuf, hashlib, binascii, gc
import song_mode, song_engine, toy_song_art
class Synth:
    def midi_note_on(self,*args): pass
    def midi_note_off(self,*args): pass
    def midi_program_change(self,*args): pass
    def midi_control_change(self,*args): pass
    def midi_bytes(self,*args): pass
    def write_reg(self,*args): pass
gc.collect()
song_engine.set_pool(bytearray(song_engine.POOL_SIZE))
e=song_engine.SongEngine(Synth())
buf=bytearray(1024)
fb=framebuf.FrameBuffer(buf,128,64,framebuf.MONO_VLSB)
expected={'axel_f': 'f7f2357d27f56fbaa3ca0339291f8d4e3bbfd4b1f473c13823950cb9970ff2b0', 'beat_it': 'd213db646570418042c263d70dc7a51f3241b86df3416a0b2f9f21b79ed60147', 'enter_sandman': '81de81778ac50fcc5827cb8972ade3000b49394cacac2ca4fd094b27287c16da', 'let_it_go': 'a870020a3959555271fbf8f2a4e83c6b3335ab18afc44104f9d145c372b37cfa', 'november_rain': 'd30408c3c308cd1659715cac7f59eda2aade6792a434458d512df922bdf17f59', 'numb': '572a219ea3d7e75d5ec5a23d64a5af56d42f993d69b805c85413effc9b530948', 'spain': 'bb5ee17f483f8821a555d7665c6c2e35cfd4801c707c8793fded1ff8ad13488d', 'still_dre': '3afc355dde3876d28bdde3e2beab04ac5fd84b597c0a8d9636d3f202e734d1c1', 'sweet_child_of_mine': '8e0b9753a2d71a87a92fa29ff937acf53064e45159c987306734d3355f1626f4', 'symphony_of_destruction': 'a6322f875adf2a825279d8b768507c498bdb6f3d140a53c01ea988c8e1ddcbf9', 'the_real_slim_shady': '70bf0622b432e9b8cc0c4a6dbe0f29f90f2ea6ed00d7db43bfa7755f168db16c', 'thriller': 'ed49321f62dc1babc7b18ab15f00098b851ada8fc961719f4a6baeee3975d263'}

songs=song_mode.list_songs()
assert len(songs)==12
for label,path,isdir in songs:
    slug=label.lower().replace(" ","_")
    with open("/song_art/"+slug+".bin","rb") as f:
        raw=f.read()
    assert binascii.hexlify(hashlib.sha256(raw).digest()).decode()==expected[slug]
    assert toy_song_art.paint(fb,label)
    assert bytes(buf)==raw
    assert e.load_preview(path,3000),label
    assert isinstance(e.buf,memoryview)
    assert e.preview_mode and e.any_active()
    e.stop_preview()
    assert not e.any_active()
    print("PASS",label,"v2 image + preview")
assert e.load([],{},song_path="/songs/Let It Go.sev")
assert e.art_name=="/songs/Let It Go.sev" and e.n_events==7733
print("PASS full song after previews")
