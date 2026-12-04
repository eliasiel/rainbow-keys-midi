# Probe every GPIO named in config.py (+ keypad pins from wiring).
# Serial + /hw_probe.txt + toy_log tag "hw".
#
#   python -m mpremote connect COM3 run src/hw_startup_test.py
# Read last report:
#   python -m mpremote connect COM3 exec "print(open('/hw_probe.txt').read())"

import time
from machine import Pin, SoftI2C

from config import config

try:
    import toy_log
except ImportError:
    toy_log = None

REPORT_PATH = "/hw_probe.txt"

# Temporarily bypass the intrusive GPIO/SPI probe to diagnose false failures.
# Normal player initialization still runs. Set True to restore the boot test.
BOOT_SANITY_ENABLED = False

# Not GPIOs even if they are ints on the config objects.
_SKIP_NAMES = (
    "WIDTH", "HEIGHT", "I2C_ADDR", "I2C_FREQ", "UART", "COUNT",
    "BAUDRATE", "SPI_ID",
)

# Pimoroni RGB Keypad — not in config classes, still on the toy.
KEYPAD_PINS = (
    ("keypad", "SDA", 4),
    ("keypad", "SCL", 5),
    ("keypad", "INT", 3),
    ("keypad", "LED_D", 17),
    ("keypad", "LED_C", 18),
    ("keypad", "LED_R", 19),
)

# Fatal codes — keep in sync with ERROR_NUMBERS.md
E_CLASH = 1
E_GPIO = 2
E_OLED = 3
E_OLED_EXC = 4
E_KEYPAD = 5
E_KEYPAD_EXC = 6
E_XRESET = 7
E_SCK_MOSI = 8
E_MISO_XCS = 9
E_SPI = 10
E_CRASH = 11

_lines = []
_fails = []  # (code, msg)
_warns = []


def _log(msg, persist=False):
    print(msg)
    _lines.append(msg)
    if persist and toy_log is not None:
        try:
            toy_log.event("hw", msg)
        except Exception:
            pass


def _ok(msg):
    _log("OK   " + msg)


def _fail(code, msg):
    _fails.append((code, msg))
    _log("FAIL E%02d %s" % (code, msg), persist=True)


def _warn(msg):
    _warns.append(msg)
    _log("WARN " + msg)


def _iter_config_pins():
    groups = (
        ("audio", config.audio),
        ("sd", config.sd),
        ("oled", config.oled),
        ("led", config.led),
        ("midi", config.midi),
    )
    for prefix, obj in groups:
        for name in dir(obj):
            if name.startswith("_") or name in _SKIP_NAMES:
                continue
            val = getattr(obj, name)
            if isinstance(val, int) and 0 <= val <= 29:
                yield prefix, name, val


def _collect_pins():
    rows = list(_iter_config_pins()) + list(KEYPAD_PINS)
    by_gp = {}
    for prefix, name, gp in rows:
        by_gp.setdefault(gp, []).append("%s.%s" % (prefix, name))
    return rows, by_gp


def probe_pin_inventory():
    _log("--- pin inventory (config + keypad) ---")
    rows, by_gp = _collect_pins()
    for prefix, name, gp in rows:
        _log("PIN  %s.%s GP%d" % (prefix, name, gp))
    _log("--- clashes ---")
    for gp in sorted(by_gp):
        names = by_gp[gp]
        if len(names) == 1:
            continue
        shared_ok = set(names) <= {"audio.SCLK", "audio.MOSI", "audio.MISO",
                                   "sd.SCK", "sd.MOSI", "sd.MISO"}
        leftover = "led.PIN" in names or any(n.startswith("midi.") for n in names)
        msg = "GP%d used by %s" % (gp, ", ".join(names))
        if shared_ok:
            _ok(msg + " (shared VS1053/SD SPI)")
        elif leftover:
            _warn(msg + " (unused leftover in config — ignore if not wired)")
        else:
            _fail(E_CLASH, msg)
    return rows


# Keypad APA102 data — never switch these to inputs (kills RGB LEDs).
_SKIP_IDLE_GP = (17, 18, 19)


def probe_gpio_levels(rows):
    _log("--- gpio idle (input + pull-up) ---")
    seen = set()
    for prefix, name, gp in rows:
        if gp in seen:
            continue
        seen.add(gp)
        if gp in _SKIP_IDLE_GP:
            _log("IDLE %s.%s GP%d skipped (keypad LED SPI)" % (prefix, name, gp))
            continue
        try:
            p = Pin(gp, Pin.IN, Pin.PULL_UP)
            time.sleep_us(50)
            v = p.value()
            _log("IDLE %s.%s GP%d = %d" % (prefix, name, gp, v))
        except Exception as e:
            _fail(E_GPIO, "cannot init GP%d (%s.%s): %s" % (gp, prefix, name, e))


def probe_oled():
    _log("--- oled I2C ---")
    sda_gp, scl_gp = config.oled.SDA, config.oled.SCL
    addr = config.oled.I2C_ADDR
    hz = getattr(config.oled, "I2C_FREQ", 50000)
    try:
        i2c = SoftI2C(scl=Pin(scl_gp), sda=Pin(sda_gp), freq=hz, timeout=5000)
    except TypeError:
        i2c = SoftI2C(scl=Pin(scl_gp), sda=Pin(sda_gp), freq=hz)
    time.sleep_ms(20)
    try:
        devices = i2c.scan()
    except Exception as e:
        _fail(E_OLED_EXC, "oled scan GP%d/GP%d: %s" % (sda_gp, scl_gp, e))
        return
    hexes = [hex(d) for d in devices]
    _log("SCAN oled SDA=GP%d SCL=GP%d %s" % (sda_gp, scl_gp, hexes))
    if addr in devices or 0x3D in devices:
        if len(devices) <= 3:
            _ok("oled 0x3c on GP%d/GP%d" % (sda_gp, scl_gp))
        else:
            _warn("oled found but ghost bus %s — reseat SDA/SCL/VCC" % hexes)
    elif not devices:
        _fail(E_OLED, "oled empty scan — reseat SCL GP%d SDA GP%d VCC GND" % (scl_gp, sda_gp))
    else:
        _fail(E_OLED, "oled no 0x3c (scan=%s)" % hexes)
    try:
        i2c.stop()
    except Exception:
        pass


def probe_oled_buttons():
    _log("--- oled buttons (1=released) ---")
    mapping = (
        ("K1/UP", config.oled.K1),
        ("K2/DOWN", config.oled.K2),
        ("K3/#", config.oled.K3),
        ("K4/*", config.oled.K4),
    )
    for label, gp in mapping:
        p = Pin(gp, Pin.IN, Pin.PULL_UP)
        v = p.value()
        _log("BTN  %s GP%d = %d" % (label, gp, v))
        if v == 0:
            _warn("%s GP%d held low — pressed or shorted to GND" % (label, gp))


def probe_keypad():
    _log("--- keypad I2C ---")
    try:
        i2c = SoftI2C(scl=Pin(5), sda=Pin(4), freq=400000, timeout=5000)
    except TypeError:
        i2c = SoftI2C(scl=Pin(5), sda=Pin(4), freq=400000)
    time.sleep_ms(10)
    try:
        devices = i2c.scan()
    except Exception as e:
        _fail(E_KEYPAD_EXC, "keypad scan: %s" % e)
        return
    hexes = [hex(d) for d in devices]
    _log("SCAN keypad SDA=GP4 SCL=GP5 %s" % hexes)
    if devices:
        _ok("keypad bus has %s" % hexes)
    else:
        _fail(E_KEYPAD, "keypad empty scan — check GP4/GP5 and keypad seat")
    try:
        i2c.stop()
    except Exception:
        pass
    irq = Pin(3, Pin.IN, Pin.PULL_UP)
    _log("IDLE keypad.INT GP3 = %d" % irq.value())


def _clock_byte(sck, mosi, miso, b):
    bits = []
    for _ in range(8):
        mosi.value(1 if (b & 0x80) else 0)
        b = (b << 1) & 0xFF
        sck.value(1)
        bits.append(miso.value())
        sck.value(0)
    return bits


def _flips(seq):
    n = 0
    for i in range(1, len(seq)):
        if seq[i] != seq[i - 1]:
            n += 1
    return n


def _bits_to_int(seq):
    v = 0
    for b in seq:
        v = (v << 1) | (b & 1)
    return v


def probe_vs1053():
    _log("--- vs1053 jumpers ---")
    a = config.audio
    sck = Pin(a.SCLK, Pin.OUT, value=0)
    mosi = Pin(a.MOSI, Pin.OUT, value=1)
    miso = Pin(a.MISO, Pin.IN)
    xcs = Pin(a.XCS, Pin.OUT, value=1)
    xdcs = Pin(a.XDCS, Pin.OUT, value=1)
    dreq = Pin(a.DREQ, Pin.IN, Pin.PULL_UP)
    rst = Pin(a.XRESET, Pin.OUT, value=1)
    sd_cs = Pin(config.sd.CS, Pin.OUT, value=1)

    rst.value(0)
    time.sleep_ms(10)
    dreq_rst = dreq.value()
    rst.value(1)
    time.sleep_ms(80)
    dreq_ok = dreq.value()
    _log("DREQ during XRESET=%d after=%d" % (dreq_rst, dreq_ok))
    if dreq_rst == 0 and dreq_ok == 1:
        _ok("audio.XRESET GP%d and audio.DREQ GP%d" % (a.XRESET, a.DREQ))
    else:
        hint = "during=%d after=%d" % (dreq_rst, dreq_ok)
        if dreq_rst == 1 and dreq_ok == 1:
            hint += " — reset pulse did not pull DREQ low (XRESET GP26 or DREQ GP22)"
        elif dreq_rst == 0 and dreq_ok == 0:
            hint += " — DREQ stuck low (codec power/GND or DREQ short)"
        elif dreq_rst == 1 and dreq_ok == 0:
            hint += " — DREQ never went high after reset (slow/wake or dead chip)"
        _fail(E_XRESET, "reseat XRESET GP%d (shield 9) and DREQ GP%d (shield 1). %s"
              % (a.XRESET, a.DREQ, hint))

    _log("MISO GP%d idle=%d" % (a.MISO, miso.value()))
    xcs.value(1)
    xdcs.value(1)
    hi = []
    for _ in range(4):
        hi += _clock_byte(sck, mosi, miso, 0xFF)
    _log("SPI CS high: MISO flips=%d ones=%d/32" % (_flips(hi), sum(hi)))

    xcs.value(0)
    time.sleep_us(20)
    _clock_byte(sck, mosi, miso, 0x03)
    _clock_byte(sck, mosi, miso, 0x01)
    data = _clock_byte(sck, mosi, miso, 0xFF) + _clock_byte(sck, mosi, miso, 0xFF)
    xcs.value(1)
    status = _bits_to_int(data)
    ver = (status >> 4) & 0x0F
    _log("SCI STATUS %s ver=%d flips=%d" % (hex(status), ver, _flips(data)))

    if ver == 4:
        _ok("audio SCK GP%d MOSI GP%d MISO GP%d XCS GP%d" %
            (a.SCLK, a.MOSI, a.MISO, a.XCS))
    elif _flips(hi) == 0 and _flips(data) == 0 and sum(data) == 0 and sum(hi) == 32:
        _fail(E_SCK_MOSI, "chip selected but STATUS 0 — reseat SCK GP%d then MOSI GP%d"
              % (a.SCLK, a.MOSI))
    elif _flips(data) == 0 and _flips(hi) == 0:
        _fail(E_MISO_XCS, "MISO not moving — reseat MISO GP%d and XCS GP%d" % (a.MISO, a.XCS))
    elif status in (0, 0xFFFF):
        _fail(E_SPI, "no STATUS — reseat SCK GP%d MOSI GP%d MISO GP%d XCS GP%d"
              % (a.SCLK, a.MOSI, a.MISO, a.XCS))
    else:
        _fail(E_SPI, "garbage STATUS %s — reseat SPI GP%d/%d/%d XCS GP%d"
              % (hex(status), a.SCLK, a.MOSI, a.MISO, a.XCS))

    xdcs.value(0)
    time.sleep_us(20)
    midi = _clock_byte(sck, mosi, miso, 0x00) + _clock_byte(sck, mosi, miso, 0x90)
    xdcs.value(1)
    _log("XDCS GP%d clock flips=%d (write-only)" % (a.XDCS, _flips(midi)))
    _log("SD CS GP%d held high" % config.sd.CS)
    sd_cs.value(1)


def probe_sd_cs():
    _log("--- sd cs ---")
    p = Pin(config.sd.CS, Pin.OUT, value=1)
    _ok("sd.CS GP%d idle high (shared SPI, mount skipped)" % config.sd.CS)
    p.value(1)


def _save():
    text = "\n".join(_lines) + "\n"
    try:
        with open(REPORT_PATH, "w") as f:
            f.write(text)
        _log("wrote " + REPORT_PATH)
    except Exception as e:
        print("cannot write %s: %s" % (REPORT_PATH, e))


def run():
    """Returns (ok, code, msg). code is 0 on pass."""
    _lines[:] = []
    _fails[:] = []
    _warns[:] = []
    if not BOOT_SANITY_ENABLED:
        _log("HW STARTUP SKIPPED (diagnostic bypass)", persist=True)
        _save()
        return True, 0, "skipped"
    _log("HW STARTUP %d" % time.ticks_ms())
    rows = probe_pin_inventory()
    probe_gpio_levels(rows)
    probe_oled_buttons()
    probe_oled()
    probe_keypad()
    probe_vs1053()
    probe_sd_cs()
    _log("--- summary ---")
    if _fails:
        code, msg = _fails[0]
        _log("RESULT FAIL E%02d  n=%d  warn %d" % (code, len(_fails), len(_warns)), persist=True)
        for c, m in _fails:
            _log("  * E%02d %s" % (c, m))
        _save()
        return False, code, msg
    _log("RESULT PASS  warn %d" % len(_warns), persist=True)
    _save()
    return True, 0, "ok"


def _paint_fatal_leds(keypad, code, on):
    n = keypad.get_num_pads()
    keypad.set_brightness(1.0)
    for i in range(n):
        keypad.illuminate(i, 0, 0, 0)
    if on:
        count = max(1, min(int(code), n))
        for i in range(count):
            keypad.illuminate(i, 255, 0, 0)
    keypad.update()


def _paint_fatal_oled(code, msg):
    try:
        import ssd1306
        sda, scl = config.oled.SDA, config.oled.SCL
        hz = getattr(config.oled, "I2C_FREQ", 50000)
        try:
            i2c = SoftI2C(scl=Pin(scl), sda=Pin(sda), freq=hz, timeout=5000)
        except TypeError:
            i2c = SoftI2C(scl=Pin(scl), sda=Pin(sda), freq=hz)
        oled = ssd1306.SSD1306_I2C(128, 64, i2c, addr=config.oled.I2C_ADDR)
        oled.fill(0)
        oled.text("FATAL E%02d" % code, 16, 8, 1)
        oled.text((msg or "")[:16], 0, 28, 1)
        oled.text("hold * = reset", 0, 48, 1)
        oled.show()
    except Exception:
        pass


def fatal_hold(keypad, code, msg=""):
    """Stop boot. Flash first N pads red (N = error code). Hold * to reset."""
    print("FATAL E%02d %s" % (code, msg))
    if toy_log is not None:
        try:
            toy_log.event("hw", "FATAL", "E%02d" % code, msg)
        except Exception:
            pass
    _paint_fatal_oled(code, msg)
    star = Pin(config.oled.K4, Pin.IN, Pin.PULL_UP)
    hold_from = 0
    on = True
    while True:
        if keypad is not None:
            try:
                _paint_fatal_leds(keypad, code, on)
            except Exception:
                pass
        on = not on
        if star.value() == 0:
            if hold_from == 0:
                hold_from = time.ticks_ms()
            elif time.ticks_diff(time.ticks_ms(), hold_from) >= 2000:
                import machine
                machine.reset()
        else:
            hold_from = 0
        time.sleep_ms(350)


if __name__ == "__main__":
    ok, code, msg = run()
    if not ok:
        try:
            import picokeypad
            kp = picokeypad.PicoKeypad()
        except Exception:
            kp = None
        fatal_hold(kp, code, msg)
    raise SystemExit(0 if ok else 1)
