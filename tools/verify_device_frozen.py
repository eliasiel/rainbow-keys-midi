import gc
import time
import os
import toy_band as band
import song_engine
class SilentSynth:
    def midi_note_on(self, *args): pass
    def midi_note_off(self, *args): pass
    def midi_program_change(self, *args): pass
    def midi_control_change(self, *args): pass
    def midi_bytes(self, *args): pass
    def write_reg(self, *args): pass
gc.collect()
engine = song_engine.SongEngine(SilentSynth())

song_engine.set_pool(bytearray(song_engine.POOL_SIZE))
assert engine.load([], {}, song_path="/songs/Let It Go.sev")
assert engine.n_events == 7733
assert engine.length_ms == 225334
assert engine.n_parts == 8
assert engine.pad_rgb(0) == song_engine.FROZEN_PAD_RGB[0]
assert isinstance(engine.buf, memoryview), "must use reserved pool"
for pad in range(8):
    engine.set_pad(pad, True)
assert all(engine.active)
engine.stop_all()
assert engine.load([], {}, song_path="/songs/Beat It.sev")
assert engine.pad_rgb(0) == song_engine.SONG_PAD_RGB[0]
import song_mode
assert any(label == "Let It Go" for label, path, directory in song_mode.list_songs())
print("PASS full-length pool load, all 8 parts, Frozen palette, normal palette restored, song listed")
