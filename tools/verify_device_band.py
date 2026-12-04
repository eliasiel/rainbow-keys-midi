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
for i in range(band.song_count()):
    assert os.stat(band.song_path(i))[6] > 0
    assert band._load(engine, i), band.song_label(i)
    assert engine.n_parts == 8
    assert band.press(engine, 0, time.ticks_ms()) == 1
    assert engine.active[0]
    assert band.press(engine, 0, time.ticks_ms()) == -1
    print("PASS", band.song_label(i), engine.n_events, "events, pads toggle")
band.leave(engine)
print("PASS all six Band arrangements")
