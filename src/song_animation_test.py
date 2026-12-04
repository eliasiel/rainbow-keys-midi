"""Standalone real-Pico A/B check. Does not replace main.py. Run with mpremote."""
import gc
import time
from machine import WDT

# Reserve the production-sized song pool before imports fragment memory.
_pool = bytearray(72058)
import song_engine
song_engine.set_pool(_pool)
from toy_audio import init_player_retry, prime_audio
from display import Display
from picokeypad import PicoKeypad
from toy_song_anim import SongAnimation, paint, DISABLE_FILE
from toy_ui import draw_pad_leds
from toy_const import MODE_SONG


class Probe:
    def __init__(self, player):
        self.player = player
        self.reset_counts()

    def reset_counts(self):
        self.ons = self.offs = self.errors = self.signature = self.commands = 0

    def __getattr__(self, name):
        return getattr(self.player,name)

    def _record(self, status, ch, a, b):
        self.signature = (self.signature*33 + status*65536 + ch*16384 + a*128 + b) & 0x0FFFFFFF
        self.commands += 1

    def _send(self,method,*args):
        try:
            getattr(self.player,method)(*args)
        except Exception:
            self.errors += 1
            raise

    def midi_note_on(self,ch,n,v):
        self._send("midi_note_on",ch,n,v)
        self._record(0x90,ch,n,v)
        self.ons += 1

    def midi_note_off(self,ch,n):
        self._send("midi_note_off",ch,n)
        self._record(0x80,ch,n,0)
        self.offs += 1

    def midi_program_change(self,ch,p):
        self._send("midi_program_change",ch,p)
        self._record(0xC0,ch,p,0)

    def midi_control_change(self,ch,c,v):
        self._send("midi_control_change",ch,c,v)
        self._record(0xB0,ch,c,v)


class GuardBus:
    def __init__(self,bus,engine):
        self.bus,self.engine,self.during = bus,engine,0

    def __getattr__(self,name):
        return getattr(self.bus,name)

    def writeto(self,addr,data):
        if self.engine.any_active():
            self.during += 1
            raise AssertionError("OLED write while song is active")
        return self.bus.writeto(addr,data)


wdt = WDT(timeout=8000)
player = init_player_retry()
wdt.feed()
disp, keypad = Display(), PicoKeypad()
keypad.set_brightness(1.0)
probe = Probe(player)
engine = song_engine.SongEngine(probe)
guard = GuardBus(disp.oled.i2c,engine)
disp.oled.i2c = guard
results = []
try:
    # Highest event density of the local .sev assets: 1175 events / 18.462s.
    # ABBA order brackets both animation trials with static-screen controls.
    for animated in (False,True,True,False):
        wdt.feed()
        engine.clear()
        assert engine.load([],{},song_path="/songs/funk_factory.sev",on_tick=lambda *a:wdt.feed())
        engine.loop = False
        animation = SongAnimation(animated)
        if animated:
            assert animation.prepare(disp,engine), animation.reason
        else:
            paint(disp.oled)
            disp.oled.show()
        prime_audio(player,hard=True)  # same preparation as normal Song mode
        probe.reset_counts()
        guard.during = 0
        lag = skipped = 0
        flash_until = [0]*8
        last_led = time.ticks_ms()
        gc.collect()  # both trials start from a collected, stable heap
        free_start = gc.mem_free()
        max_poll = max_led = 0
        for part in range(engine.n_parts):
            engine.set_pad(part,True)
        if animated:
            # Even accidental display calls are blocked by the real driver.
            disp.oled.show()
            disp.oled.poweron()
            disp.oled.contrast(255)
        while engine.any_active():
            wdt.feed()
            poll_begin = time.ticks_ms()
            engine.poll(budget=200)
            max_poll = max(max_poll,time.ticks_diff(time.ticks_ms(),poll_begin))
            lag = max(lag,engine.last_lag_ms)
            skipped += engine.last_skipped
            now = time.ticks_ms()
            for pad in engine.consume_hit_pads():
                flash_until[pad] = time.ticks_add(now,70)
            if time.ticks_diff(now,last_led) >= 20:
                sounding = 0
                for pad in range(8):
                    if time.ticks_diff(flash_until[pad],now) > 0:
                        sounding |= 1 << pad
                led_begin = time.ticks_ms()
                draw_pad_leds(keypad,MODE_SONG,engine.active_mask(),sounding,
                              now_ms=now,song_engine=engine)
                max_led = max(max_led,time.ticks_diff(time.ticks_ms(),led_begin))
                last_led = now
            time.sleep_ms(0)
        wdt.feed()
        assert animation.stop(engine)
        results.append(dict(animation=animated,ons=probe.ons,offs=probe.offs,
                            commands=probe.commands,signature=probe.signature,
                            skipped=skipped,errors=probe.errors,max_lag_ms=lag,
                            max_poll_ms=max_poll,max_led_ms=max_led,free_start=free_start,
                            oled_writes_during=guard.during))
        print("SONG_ANIMATION_AB",results[-1])
        time.sleep_ms(150)
    reference = results[0]
    for result in results:
        assert all(result[key] == reference[key] for key in ("ons","offs","commands","signature")), "MIDI sequence changed"
        assert result["skipped"] == 0, "events skipped"
        assert result["errors"] == 0, "MIDI driver errors"
        assert result["oled_writes_during"] == 0
    baseline_lag = max(result["max_lag_ms"] for result in results if not result["animation"])
    animation_lag = max(result["max_lag_ms"] for result in results if result["animation"])
    assert animation_lag <= baseline_lag, "timing regressed"
    print("SONG_ANIMATION_TEST_PASS")
except Exception as error:
    engine.stop_all()
    try:
        animation.stop(engine)
    except Exception:
        pass
    with open(DISABLE_FILE,"w") as marker:
        marker.write("A/B test failed: " + str(error))
    print("SONG_ANIMATION_TEST_FAIL",repr(error))
finally:
    engine.stop_all()
    for pad in range(16):
        keypad.illuminate(pad,0,0,0)
    keypad.update()
    print("SONG_ANIMATION_TEST_DONE")
    time.sleep_ms(300)
    import machine
    machine.reset()
