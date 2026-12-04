"""Standalone listening test. Does not change production firmware or volume.

Pads 0/red: current intro. 1/green: dry MIDI + strict 500 kHz transport.
2/blue: same dry transport with OLED and RGB traffic paused during the tune.
Pad 15/white: stop and reboot back to the unchanged toy. Auto-exits after 5 min.
At launch, plays each version once, then waits for pad selections.

Source: https://www.vlsi.fi/fileadmin/datasheets/vs1053.pdf sections 8.9,
9.6 and 10.11.4. config1 low nibble=1 disables global MIDI reverb.
"""
import time

CONFIG1_ADDR = 0x1E03
REG_BASS = 0x02
PROFILES = ("CURRENT", "DRY + STRICT SPI", "DRY + QUIET BUS")
COLORS = ((180, 25, 15), (15, 180, 40), (25, 70, 200))
RUN_MS = 300000


class CleanMidi:
    """Send identical MIDI bytes, but refuse to write when DREQ is not ready."""
    def __init__(self, player):
        self.player = player
        self.buffer = bytearray(6)
        self.timeouts = 0
        self.messages = 0
        self.max_wait_ms = 0

    def __getattr__(self, name):
        return getattr(self.player, name)

    def midi_bytes(self, *values):
        need = len(values) * 2
        if need > len(self.buffer):
            raise ValueError("test expects short MIDI messages")
        for i, value in enumerate(values):
            self.buffer[i * 2] = 0
            self.buffer[i * 2 + 1] = value & 255
        p = self.player
        p._prepare_bus()
        start = time.ticks_ms()
        ready = p.wait_ready(timeout_ms=20)
        self.max_wait_ms = max(self.max_wait_ms, time.ticks_diff(time.ticks_ms(), start))
        if not ready:
            self.timeouts += 1
            raise OSError("DREQ timeout: MIDI was not sent")
        p.xdcs.value(0)
        try:
            # Match the working driver's bytearray path; avoid this project's
            # known memoryview/SoftSPI quirks for the short program messages.
            p.spi.write(self.buffer if need == len(self.buffer) else self.buffer[:need])
        finally:
            p.xdcs.value(1)
        self.messages += 1

    def midi_note_on(self, channel, note, velocity):
        self.midi_bytes(0x90 | (channel & 15), note, velocity)

    def midi_note_off(self, channel, note):
        self.midi_bytes(0x80 | (channel & 15), note, 0)

    def midi_program_change(self, channel, program):
        self.midi_bytes(0xC0 | (channel & 15), program)

    def midi_control_change(self, channel, controller, value):
        self.midi_bytes(0xB0 | (channel & 15), controller, value)


def read_config1(player):
    player.write_reg(player.REG_WRAMADDR, CONFIG1_ADDR)
    return player.read_reg(player.REG_WRAM)


def write_config1(player, value):
    player.write_reg(player.REG_WRAMADDR, CONFIG1_ADDR)
    player.write_reg(player.REG_WRAM, value)


def apply_profile(player, saved, dry):
    # Preserve volume, MIDI channel gain, velocities, notes and instruments.
    player.SPI_BAUDRATE = 500000 if dry else saved["spi_hz"]
    player.write_reg(REG_BASS, 0 if dry else saved["bass"])
    write_config1(player, (saved["config1"] & 0xFFF0) | 1 if dry else saved["config1"])
    if player.read_reg(player.REG_VOL) != saved["volume"]:
        raise RuntimeError("volume changed unexpectedly")
    if read_config1(player) != ((saved["config1"] & 0xFFF0) | 1 if dry else saved["config1"]):
        raise RuntimeError("reverb setting did not read back")


def _feed(watchdog):
    if watchdog is not None:
        watchdog.feed()


def _pause(ms, watchdog):
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < ms:
        _feed(watchdog)
        time.sleep_ms(10)


def _log(*items):
    # Only used while the engine is stopped.
    line = " ".join(str(item) for item in items)
    print("AUDIO_TEST", line)
    try:
        with open("/audio_quality_test.log", "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _silence(player, watchdog=None):
    for ch in range(16):
        _feed(watchdog)
        player.midi_control_change(ch, 64, 0)
        player.midi_control_change(ch, 120, 0)
        player.midi_control_change(ch, 123, 0)


def _selectors(keypad):
    for pad in range(16):
        color = COLORS[pad] if pad < 3 else ((50, 50, 50) if pad == 15 else (0, 0, 0))
        keypad.illuminate(pad, *color)
    keypad.update()


def main():
    from machine import WDT, reset
    watchdog = WDT(timeout=8000)
    _feed(watchdog)
    import picokeypad
    _feed(watchdog)
    from display import Display
    _feed(watchdog)
    from toy_audio import init_player_retry, _vs1053_ok, wake_rtmidi
    _feed(watchdog)
    from song_engine import SongEngine
    import toy_anims
    import toy_startup
    import startup_rgb
    _feed(watchdog)

    keypad = picokeypad.PicoKeypad()
    keypad.set_brightness(1.0)  # match the production startup's LED load
    disp = Display()
    _feed(watchdog)
    player = init_player_retry(settle_ms=100, attempts=2)
    _feed(watchdog)
    if not _vs1053_ok(player):
        raise RuntimeError("VS1053 not ready")
    saved = {"volume": player.read_reg(player.REG_VOL),
             "bass": player.read_reg(REG_BASS), "config1": read_config1(player),
             "spi_hz": player.SPI_BAUDRATE}
    engine = SongEngine(player)
    _log("START", "volume=" + hex(saved["volume"]), "bass=" + hex(saved["bass"]),
         "config1=" + hex(saved["config1"]), "reverb=" + str(saved["config1"] & 15))
    started = time.ticks_ms()

    def label(profile):
        _silence(player, watchdog)
        color = COLORS[profile]
        for pad in range(16):
            keypad.illuminate(pad, *color)
        keypad.update()
        oled = getattr(disp, "oled", None)
        if oled is not None:
            oled.fill(0)
            oled.text("AUDIO TEST", 0, 0, 1)
            oled.text(PROFILES[profile], 0, 20, 1)
            oled.text("Volume unchanged", 0, 42, 1)
            oled.show()
        _feed(watchdog)

    def play(profile):
        label(profile)
        _log("PLAY", profile, PROFILES[profile])
        _pause(700, watchdog)
        # OLED initialization can upset the codec: establish MIDI first, then
        # apply the test-only settings. No reload after those settings.
        wake_rtmidi(player)
        apply_profile(player, saved, profile != 0)
        strict = CleanMidi(player)
        engine.vs = strict if profile else player
        draw = startup_rgb.draw_frame
        try:
            if profile == 2:
                startup_rgb.draw_frame = lambda *args: None
            ok = toy_startup.run(engine, keypad, toy_anims,
                                 None if profile == 2 else getattr(disp, "oled", None),
                                 watchdog=watchdog)
        finally:
            startup_rgb.draw_frame = draw
            engine.clear()
            engine.vs = player
            _silence(player, watchdog)
        metrics = dict(toy_startup.LAST_TIMING or {})
        metrics["dreq_timeouts"] = strict.timeouts
        metrics["max_dreq_wait_ms"] = strict.max_wait_ms
        metrics["volume_after"] = player.read_reg(player.REG_VOL)
        metrics["config1_after"] = read_config1(player)
        metrics["visuals_active"] = profile != 2
        _log("RESULT", profile, "ok=" + str(ok), metrics)
        if metrics["volume_after"] != saved["volume"]:
            raise RuntimeError("test did not preserve master volume")
        _selectors(keypad)
        _pause(1000, watchdog)

    try:
        _selectors(keypad)
        _log("LISTEN: red/current, green/dry+strict, blue/dry+quiet. Starting in 3 seconds.")
        _pause(3000, watchdog)
        for profile in range(3):
            play(profile)
        _log("READY: tap pad 0=red/current, 1=green/clean, 2=blue/quiet; 15=exit")
        print("AUDIO_TEST_READY")
        last_buttons = keypad.get_button_states()
        while time.ticks_diff(time.ticks_ms(), started) < RUN_MS:
            _feed(watchdog)
            buttons = keypad.get_button_states()
            pressed = buttons & ~last_buttons
            if pressed & (1 << 15):
                break
            for profile in range(3):
                if pressed & (1 << profile):
                    play(profile)
                    break
            last_buttons = keypad.get_button_states()
            time.sleep_ms(10)
    finally:
        engine.clear()
        engine.vs = player
        _silence(player, watchdog)
        apply_profile(player, saved, False)
        keypad.clear()
        keypad.update()
        _log("STOP; original settings restored. Rebooting unchanged main firmware.")
        _pause(200, watchdog)
        reset()


if __name__ == "__main__":
    main()
