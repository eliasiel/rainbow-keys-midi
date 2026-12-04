# OLED + 4 menu buttons. 40s then summary.
# Suite: python hw_tests/run.py buttons
#   python -m mpremote connect COM3 run src/oled_button_test.py
#
# Each button: GPIO to GND. Idle=1, press=0.
# UP=GP6  DOWN=GP2  #=GP8  *=GP9   (matches display.py)

from machine import Pin, SoftI2C
import time

SDA, SCL = 1, 0
BUTTONS = (
    (6, "UP", 9),
    (2, "DOWN", 4),
    (8, "#", 11),
    (9, "*", 12),
)
WATCH_EXTRA = ((7, "GP7 leftover", 10),)
SECONDS = 40


def _oled():
    try:
        import ssd1306
        i2c = SoftI2C(scl=Pin(SCL), sda=Pin(SDA), freq=50_000)
        oled = ssd1306.SSD1306_I2C(128, 64, i2c, addr=0x3C)
        return oled
    except Exception as e:
        print("OLED skip:", e)
        return None


def _draw(oled, line, hits, left):
    if oled is None:
        return
    try:
        oled.fill(0)
        oled.text("BUTTON TEST", 0, 0, 1)
        oled.text(line[:16], 0, 16, 1)
        oled.text("U%d D%d # %d *%d" % (
            hits.get("UP", 0), hits.get("DOWN", 0),
            hits.get("#", 0), hits.get("*", 0)), 0, 32, 1)
        oled.text("%ds left" % left, 0, 48, 1)
        oled.show()
    except Exception:
        pass


print("Buttons: GPIO---GND  UP=GP6 DOWN=GP2 #=GP8 *=GP9")
print("Press each button. Test ends in %ds." % SECONDS)

oled = _oled()
pins = []
for gp, name, header in BUTTONS + WATCH_EXTRA:
    p = Pin(gp, Pin.IN, Pin.PULL_UP)
    v = p.value()
    stuck = " STUCK-LOW" if v == 0 else ""
    print("  %s GP%d header pin %d idle=%d%s" % (name, gp, header, v, stuck))
    pins.append((p, name, gp, header, v))

hits = {name: 0 for _, name, _ in BUTTONS}
_draw(oled, "press buttons", hits, SECONDS)

t0 = time.ticks_ms()
last_draw = t0
try:
    while time.ticks_diff(time.ticks_ms(), t0) < SECONDS * 1000:
        now = time.ticks_ms()
        for i, (p, name, gp, header, last) in enumerate(pins):
            v = p.value()
            if v != last:
                pins[i] = (p, name, gp, header, v)
                if v == 0:
                    hits[name] = hits.get(name, 0) + 1
                    print("PRESS  %s  GP%d pin%d" % (name, gp, header))
                    _draw(oled, "PRESS %s" % name, hits, SECONDS - time.ticks_diff(now, t0) // 1000)
                else:
                    print("release %s  GP%d" % (name, gp))
        if time.ticks_diff(now, last_draw) >= 1000:
            last_draw = now
            left = max(0, SECONDS - time.ticks_diff(now, t0) // 1000)
            _draw(oled, "press buttons", hits, left)
        time.sleep_ms(30)
except KeyboardInterrupt:
    print("stopped")

print("")
print("SUMMARY")
ok = True
for gp, name, header in BUTTONS:
    n = hits.get(name, 0)
    print("  %s GP%d header pin %d  presses=%d" % (name, gp, header, n))
    if n < 1:
        ok = False
extra = hits.get("GP7 leftover", 0)
if extra:
    print("  GP7 also fired (%d) — leftover SD/button wire?" % extra)
if ok:
    print("PASS — all four buttons seen")
else:
    print("FAIL — wire missing buttons GPIO to GND, then rerun")
if oled is not None:
    try:
        oled.fill(0)
        oled.text("PASS" if ok else "FAIL", 40, 24, 1)
        oled.show()
    except Exception:
        pass
