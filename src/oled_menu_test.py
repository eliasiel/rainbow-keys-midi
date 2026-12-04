# OLED menu stress test — NO audio, NO SD, NO SPI, NO keypad.
# Isolates the display from kid_midi_toy logic.
#
# Run (close REPL on COM3 first):
#   python -m mpremote connect COM3 run src/oled_menu_test.py
#
# Interpret:
#   Stays on menu, stats climb        -> wiring OK; blanking in toy = SPI/logic
#   Blanks / GHOST scan / show_fail   -> wiring, VCC, or loose dupont
#   * button exits and prints summary

import time
from config import config
from display import Display

MENU = ("Piano", "Drums", "Loop", "Songs")
REFRESH_MS = 250   # menu redraw interval (lower = faster stress test)
SCAN_EVERY = 5      # full I2C scan every N refreshes


def _scan_hex(disp):
    i2c = getattr(disp, "i2c", None)
    if i2c is None:
        return None
    try:
        return [hex(a) for a in i2c.scan()]
    except Exception as e:
        return ["err:%s" % e]


def _scan_ok(devices):
    if not devices:
        return False
    if len(devices) > 3:
        return False
    addrs = {int(x, 16) if isinstance(x, str) else x for x in devices}
    if 0x3C in addrs or 0x3D in addrs:
        return len(addrs - {0x3C, 0x3D}) <= 1
    return False


def _draw(disp, cursor, stats, scan_line, msg=""):
    oled = disp.oled
    if oled is None:
        return False
    try:
        oled.fill(0)
        oled.text("OLED MENU TEST", 0, 0, 1)
        oled.text("no SPI/SD", 0, 10, 1)
        for i, name in enumerate(MENU):
            y = 22 + i * 10
            mark = ">" if i == cursor else " "
            oled.text("%s%s" % (mark, name[:14]), 0, y, 1)
        oled.text(
            "up=%d ok=%d fail=%d" % (stats["up"], stats["ok"], stats["fail"]),
            0, 54, 1,
        )
        if msg:
            oled.text(msg[:16], 64, 54, 1)
        if scan_line:
            oled.text(scan_line[:16], 0, 44, 1)
        oled.show()
        stats["ok"] += 1
        return True
    except OSError as e:
        stats["fail"] += 1
        print("show fail", e, "errno", getattr(e, "errno", "?"))
        disp.oled = None
        return False


def main():
    sda = config.oled.SDA
    scl = config.oled.SCL
    print("=" * 40)
    print("OLED MENU TEST (I2C only)")
    print("config SDA=GP%d SCL=GP%d" % (sda, scl))
    print("UP/DOWN move  # pick  * exit")
    print("=" * 40)

    disp = Display()
    if disp.oled is None:
        print("FAIL: OLED not initialized")
        sc = _scan_hex(disp)
        print("scan:", sc)
        if sc and len(sc) > 3:
            print("-> GHOST bus (loose SDA/SCL or VCC)")
        return

    if getattr(disp, "_oled_sda", None) is not None:
        print(
            "live bus SDA=GP%d SCL=GP%d"
            % (disp._oled_sda, disp._oled_scl)
        )
    sc = _scan_hex(disp)
    print("scan:", sc, "ok" if _scan_ok(sc) else "BAD")

    cursor = 0
    stats = {"up": 0, "ok": 0, "fail": 0, "revive": 0}
    t0 = time.ticks_ms()
    last_btn = {"UP": False, "DOWN": False, "*": False, "#": False}
    last_refresh = 0
    refresh_n = 0
    scan_line = ""

    _draw(disp, cursor, stats, scan_line)

    while True:
        now = time.ticks_ms()
        stats["up"] = time.ticks_diff(now, t0) // 1000

        if time.ticks_diff(now, last_refresh) >= REFRESH_MS:
            last_refresh = now
            refresh_n += 1
            if refresh_n % SCAN_EVERY == 0:
                sc = _scan_hex(disp)
                if sc is None:
                    scan_line = "scan:?"
                elif not sc:
                    scan_line = "scan:EMPTY"
                elif not _scan_ok(sc):
                    scan_line = "GHOST %d" % len(sc)
                else:
                    scan_line = "scan OK"
            if disp.oled is None:
                if disp.revive_oled():
                    stats["revive"] += 1
                    print("+ revive ok t=%ds" % stats["up"])
                else:
                    stats["fail"] += 1
                    print("+ revive FAIL t=%ds scan=%s" % (stats["up"], _scan_hex(disp)))
            else:
                _draw(disp, cursor, stats, scan_line)

        btn = disp.read_buttons()
        edge_up = btn.get("UP") and not last_btn.get("UP")
        edge_dn = btn.get("DOWN") and not last_btn.get("DOWN")
        edge_hash = btn.get("#") and not last_btn.get("#")
        edge_star = btn.get("*") and not last_btn.get("*")
        last_btn = btn

        if edge_up:
            cursor = (cursor - 1) % len(MENU)
            _draw(disp, cursor, stats, scan_line, "UP")
        elif edge_dn:
            cursor = (cursor + 1) % len(MENU)
            _draw(disp, cursor, stats, scan_line, "DN")
        elif edge_hash:
            _draw(disp, cursor, stats, scan_line, "OK")
            print("picked:", MENU[cursor])
        elif edge_star:
            break

        time.sleep_ms(20)

    print("")
    print("SUMMARY t=%ds show_ok=%d show_fail=%d revive=%d"
          % (stats["up"], stats["ok"], stats["fail"], stats["revive"]))
    if stats["fail"] or stats["revive"]:
        print("-> Likely WIRING / VCC / dupont (failed even without SPI)")
    elif stats["ok"] > 10:
        print("-> OLED stable here; toy blanking = SPI/SD/logic conflict")
    try:
        if disp.oled:
            disp.oled.fill(0)
            disp.oled.text("TEST DONE", 24, 28, 1)
            disp.oled.show()
    except Exception:
        pass
    print("Done.")


if __name__ == "__main__":
    main()
