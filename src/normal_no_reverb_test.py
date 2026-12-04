"""Run the unchanged toy with global MIDI reverb off, only for this session.

No production files are edited. Master/channel volumes, velocities, SPI speed,
instruments, OLED/RGB and modes retain their normal behavior. Reset restores
the regular main.py boot. The runtime hook reapplies dry mode after each MIDI
reload, so changing modes cannot silently enable reverb again.
"""


def main():
    import gc
    from machine import WDT
    watchdog = WDT(timeout=8000)
    watchdog.feed()
    # Reserve the same permanent song buffer as main.py, before heavy imports.
    gc.collect()
    pool = bytearray(72058)
    import song_engine
    song_engine.set_pool(pool)
    watchdog.feed()
    from midi_keypad_demo import VS1053
    original_load = VS1053.load_rtmidi

    def load_dry(player):
        original_load(player)
        volume_before = player.read_reg(player.REG_VOL)
        player.write_reg(player.REG_WRAMADDR, 0x1E03)
        config1 = player.read_reg(player.REG_WRAM)
        player.write_reg(player.REG_WRAMADDR, 0x1E03)
        player.write_reg(player.REG_WRAM, (config1 & 0xFFF0) | 1)
        player.write_reg(player.REG_WRAMADDR, 0x1E03)
        actual = player.read_reg(player.REG_WRAM)
        volume_after = player.read_reg(player.REG_VOL)
        if actual != (config1 & 0xFFF0) | 1:
            raise RuntimeError("dry normal test: reverb readback failed")
        if volume_before != volume_after:
            raise RuntimeError("dry normal test: unexpected volume change")
        print("DRY_NORMAL reverb=OFF config1=%s volume=%s unchanged spi=%d" % (
            hex(actual), hex(volume_after), player.SPI_BAUDRATE))
        watchdog.feed()

    VS1053.load_rtmidi = load_dry
    try:
        print("DRY_NORMAL starting the regular toy; reset returns to original boot")
        import kid_midi_toy
        watchdog.feed()
        kid_midi_toy.main()
    finally:
        VS1053.load_rtmidi = original_load


if __name__ == "__main__":
    main()
