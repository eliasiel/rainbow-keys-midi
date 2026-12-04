"""Host regression checks for Easy Loop timing."""
import importlib.util
import sys
import types

logger = types.ModuleType("toy_log")
logger.event = lambda *args: None
sys.modules["toy_log"] = logger

clock = types.ModuleType("time")
clock.now = 0
clock.ticks_ms = lambda: clock.now
clock.ticks_add = lambda a, b: a + b
clock.ticks_diff = lambda a, b: a - b
sys.modules["time"] = clock
driver = types.ModuleType("midi_keypad_demo")
driver.hsv_to_rgb = lambda *args: (0, 0, 0)
sys.modules["midi_keypad_demo"] = driver
const = types.ModuleType("toy_const")
for name, value in dict(NUM_CHORD_PADS=16, LOOP_DRUM_PADS=8, BEATS=4,
                        CHANNEL=0, VELOCITY=110, INSTRUMENT=0, DRUM_CH=9).items():
    setattr(const, name, value)
sys.modules["toy_const"] = const
spec = importlib.util.spec_from_file_location("loop", "src/toy_loop.py")
loop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loop)

class Player:
    def __init__(self): self.events = []
    def note_on(self, note, velocity, channel): self.events.append(("on", channel, note))
    def note_off(self, note, channel): self.events.append(("off", channel, note))
    def program_change(self, *args): pass
    def midi_bytes(self, *args): pass

p = Player()
def tick(now, buttons=0):
    clock.now = now
    loop.tick(p, None, buttons, now)
def attacks():
    return len([e for e in p.events if e[0] == "on" and e[1] == 0])

loop.enter_loop(p, None)
clock.now = 2399
loop.on_pad_press(p, 8)
tick(2400)
assert attacks() == 4, "first press near old bar must sound once"
tick(2500)
loop.on_pad_press(p, 9)
tick(2600, 1 << 8)
assert attacks() == 4, "change must wait for beat"
tick(2999, 1 << 8)
assert attacks() == 8 and loop.active_chord_pad() == 9
tick(3599, 1 << 8)
assert attacks() == 8, "held old pad must not override new selection"
loop.on_pad_press(p, 9)
tick(4799)
assert attacks() == 12, "bar retrigger must happen once"
before = attacks()
tick(20000)
assert attacks() == before + 4, "missed bars must not burst"
loop.exit_loop(p, None)
loop.enter_loop(p, None)
clock.now = 21000
loop.on_pad_press(p, 0)
tick(21000)
assert ("on", 9, 36) in p.events
before = attacks()
clock.now = 21100
loop.on_pad_press(p, 8)
tick(21100)
assert attacks() == before
tick(21600)
assert attacks() == before + 4, "first chord must join running drums on beat"
loop.on_pad_press(p, 9)
loop.exit_loop(p, None)
tick(24000)
assert attacks() == before + 4, "queued chord must not leak after exit"
print("PASS: beat sync, single attack, held pads, stalled updates, drums, mode exit")
