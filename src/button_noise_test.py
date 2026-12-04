"""Silent amplifier/button isolation test; production code and volume untouched.

Four 10-second phases: input only, LEDs only, OLED only, slow input only.
No note-on calls. After the automatic cycle: hold # one second for next mode;
hold * two seconds to restore settings and reboot the normal toy.
"""
import time

PHASE_MS = 10000
TOTAL_MS = 300000
NAMES = ("1 INPUT ONLY", "2 LED RESPONSE", "3 OLED RESPONSE", "4 QUIET SCAN")
STAR = 1 << 18
HASH = 1 << 19


def feed(watchdog):
    watchdog.feed()


def main():
    from machine import WDT, I2C, Pin, reset
    watchdog = WDT(timeout=8000)
    import picokeypad
    feed(watchdog)
    from display import Display
    feed(watchdog)
    from toy_audio import init_player_retry
    feed(watchdog)

    keypad = picokeypad.PicoKeypad()
    keypad.set_brightness(1.0)
    disp = Display()
    feed(watchdog)
    player = init_player_retry(settle_ms=100, attempts=2)
    volume = player.read_reg(player.REG_VOL)
    # Silence once, during setup. There are NO VS1053 writes on button presses.
    for ch in range(16):
        feed(watchdog)
        player.midi_control_change(ch, 64, 0)
        player.midi_control_change(ch, 120, 0)
        player.midi_control_change(ch, 123, 0)

    started = time.ticks_ms()
    names = ("UP", "DOWN", "*", "#")
    base = ((30, 0, 0), (30, 15, 0), (0, 30, 0), (0, 15, 30))
    presses_total = 0

    def read_inputs():
        word = keypad.get_button_states()
        buttons = disp.read_buttons()
        for i, name in enumerate(names):
            if buttons.get(name):
                word |= 1 << (16 + i)
        return word

    def static_leds():
        for i in range(16):
            keypad.illuminate(i, *base[i % 4])
        keypad.update()

    def show(mode, presses=None):
        oled = getattr(disp, "oled", None)
        if oled is None:
            return
        oled.fill(0)
        oled.text("SILENT AMP TEST", 0, 0, 1)
        oled.text(NAMES[mode], 0, 16, 1)
        oled.text("Press any button", 0, 32, 1)
        if presses is not None:
            oled.text("Presses: %d" % presses, 0, 48, 1)
        else:
            oled.text("No notes sent", 0, 48, 1)
        oled.show()

    def phase(mode, duration):
        nonlocal presses_total
        # Explicit pins prevent I2C0 defaults from stealing the OLED GP0/GP1.
        hz = 100000 if mode == 3 else 400000
        keypad._i2c = I2C(0, sda=Pin(4), scl=Pin(5), freq=hz)
        static_leds()
        show(mode)
        print("BUTTON_NOISE PHASE", NAMES[mode], "scan_hz", hz,
              "poll_ms", 20 if mode == 3 else 5,
              "press buttons now; no notes will play")
        start = time.ticks_ms()
        previous = read_inputs()
        star_start = None
        hash_start = None
        hash_armed = not bool(previous & HASH)
        presses = 0
        scans = 0
        outcome = "elapsed"
        while time.ticks_diff(time.ticks_ms(), start) < duration:
            feed(watchdog)
            now = time.ticks_ms()
            word = read_inputs()
            scans += 1
            pressed = word & ~previous
            released = previous & ~word
            if pressed:
                presses += 1
                presses_total += 1
            if mode == 1 and (pressed or released):
                for i in range(16):
                    color = (180, 180, 180) if word & (1 << i) else base[i % 4]
                    keypad.illuminate(i, *color)
                keypad.update()
            elif mode == 2 and pressed:
                show(mode, presses)
            # No event-triggered OLED, LED, SPI, MIDI, logging or printing in
            # modes 0/3. Counters remain in RAM until the phase is over.
            if word & STAR:
                if star_start is None:
                    star_start = now
                elif time.ticks_diff(now, star_start) >= 2000:
                    outcome = "exit"
                    break
            else:
                star_start = None
            if not word & HASH:
                hash_armed = True
                hash_start = None
            elif hash_armed:
                if hash_start is None:
                    hash_start = now
                elif time.ticks_diff(now, hash_start) >= 1000:
                    outcome = "next"
                    break
            previous = word
            time.sleep_ms(20 if mode == 3 else 5)
        status = player.read_reg(player.REG_STATUS)
        actual_volume = player.read_reg(player.REG_VOL)
        if actual_volume != volume:
            raise RuntimeError("unexpected volume change")
        print("BUTTON_NOISE RESULT", NAMES[mode], "presses", presses,
              "scans", scans, "volume", hex(actual_volume),
              "status", hex(status), "gbuf_overload", bool(status & 0x0800),
              "note_ons", 0, "outcome", outcome)
        return outcome

    print("BUTTON_NOISE START volume", hex(volume))
    print("Press pads/menu buttons during each 10-second phase.")
    print("Hold # 1s to advance; hold * 2s to exit. Main firmware unchanged.")
    try:
        for mode in range(4):
            if phase(mode, PHASE_MS) == "exit":
                return
        print("BUTTON_NOISE_READY")
        print("Quiet input mode stays active. Hold # for next mode; * to exit.")
        mode = 3
        while time.ticks_diff(time.ticks_ms(), started) < TOTAL_MS:
            remaining = TOTAL_MS - time.ticks_diff(time.ticks_ms(), started)
            outcome = phase(mode, max(0, remaining))
            if outcome == "exit":
                break
            mode = (mode + 1) % 4
    finally:
        feed(watchdog)
        keypad._i2c = I2C(0, sda=Pin(4), scl=Pin(5), freq=400000)
        keypad.clear()
        keypad.update()
        print("BUTTON_NOISE STOP presses", presses_total, "rebooting original main")
        time.sleep_ms(100)
        reset()


if __name__ == "__main__":
    main()
