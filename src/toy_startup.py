"""Rainbow Keys: OLED, SEV and RGB share one 5220 ms presentation clock.

OLED differences are sent in small I2C transactions between MIDI polls. The
opening is shortened and visual frames are skipped when the bus is busy.
No SD access, bus speed changes, full-screen show(), or logging during music.
"""
import time

INTRO_OLBM = "/rainbow_keys_intro.olbm"
INTRO_SEV = "/rainbow_keys_intro.sev"
FRAME_MS = 60
FRAME_COUNT = 87
DURATION_MS = FRAME_MS * FRAME_COUNT
OLED_CHUNK_BYTES = 16
OLED_MIN_FRAME_MS = 100
OLED_FINAL_MS = 4320
LAST_TIMING = None


def _feed(watchdog):
    if watchdog is not None:
        watchdog.feed()


def _warn(reason):
    print("Rainbow Keys intro fallback:", reason)
    try:
        import toy_log
        toy_log.event("boot", "intro_fallback", reason)
    except Exception:
        pass


def _oled_frame(elapsed):
    # Compress opening sparkles to 180 ms. Hold the finale through the end.
    if elapsed < 180:
        return min(10, max(0, elapsed * 11 // 180))
    return min(FRAME_COUNT - 1, 11 + (elapsed - 180) * 75 // (OLED_FINAL_MS - 180))


class OledPump:
    """One short SSD1306 I2C operation per step, changed bytes only.

    Shadow starts from the framebuffer already on the display. Runs stay within
    a page and 16 columns. Separate command/data operations allow MIDI polls
    between them. Failed writes are never retried during music.
    """
    def __init__(self, oled):
        self.bus = oled.i2c
        self.addr = oled.addr
        self.width = oled.width
        self.buf = oled.buffer
        self.sent = bytearray(self.buf)
        self.command = bytearray((0, 0x21, 0, 0, 0x22, 0, 0))
        self.data = bytearray(OLED_CHUNK_BYTES + 1)
        self.data[0] = 0x40
        self.view = memoryview(self.data)
        self.pos = 0
        self.end = 0
        self.pending = False
        self.busy = False
        self.bytes_sent = 0
        self.transactions = 0

    def begin(self):
        self.pos = 0
        self.pending = False
        self.busy = True

    def step(self):
        if not self.busy:
            return
        pos = self.pos
        if self.pending:
            n = self.end - pos
            self.data[1:n + 1] = self.buf[pos:self.end]
            self.bus.writeto(self.addr, self.view[:n + 1])
            self.sent[pos:self.end] = self.buf[pos:self.end]
            self.bytes_sent += n
            self.transactions += 1
            self.pos = self.end
            self.pending = False
            return
        size = len(self.buf)
        while pos < size and self.buf[pos] == self.sent[pos]:
            pos += 1
        if pos == size:
            self.busy = False
            return
        page = pos // self.width
        limit = min(size, (page + 1) * self.width, pos + OLED_CHUNK_BYTES)
        end = pos + 1
        for i in range(pos + 1, limit):
            if self.buf[i] != self.sent[i]:
                end = i + 1
        self.command[2] = pos % self.width
        self.command[3] = (end - 1) % self.width
        self.command[5] = page
        self.command[6] = page
        self.bus.writeto(self.addr, self.command)
        self.transactions += 1
        self.pos = pos
        self.end = end
        self.pending = True


class _MidiProbe:
    """Count actual successful driver calls, without serial/flash I/O."""
    def __init__(self, player):
        self.player = player
        self.note_ons = 0
        self.note_offs = 0
        self.errors = 0

    def __getattr__(self, name):
        return getattr(self.player, name)

    def midi_note_on(self, ch, note, velocity):
        try:
            self.player.midi_note_on(ch, note, velocity)
            self.note_ons += 1
        except Exception:
            self.errors += 1
            raise

    def midi_note_off(self, ch, note):
        try:
            self.player.midi_note_off(ch, note)
            self.note_offs += 1
        except Exception:
            self.errors += 1
            raise


def _play(engine, keypad, rgb, stream, oled, pump, watchdog):
    timing = {"strategy": "shared_clock_chunked_oled", "oled_frames": 0,
              "oled_frames_rendered": 0, "oled_last_frame": -1,
              "oled_last_complete_ms": 0, "oled_blit_ms": 0,
              "oled_show_ms": 0, "oled_max_step_ms": 0,
              "rgb_frames": 0, "midi_skipped": 0, "midi_max_lag_ms": 0}
    original_player = engine.vs
    probe = _MidiProbe(original_player)
    engine.vs = probe
    engine.loop = False
    last_rgb = -1
    last_visual = -1
    last_render = -OLED_MIN_FRAME_MS
    last_step_ms = 8
    last_blit_ms = 5
    first_step = True
    try:
        for part in range(4):
            engine.set_pad(part, True)
        master_start = engine.play_start
        while True:
            _feed(watchdog)
            elapsed = time.ticks_diff(time.ticks_ms(), master_start)
            if elapsed >= DURATION_MS:
                break
            engine.poll(budget=80)
            timing["midi_skipped"] += engine.last_skipped
            timing["midi_max_lag_ms"] = max(timing["midi_max_lag_ms"], engine.last_lag_ms)
            elapsed = time.ticks_diff(time.ticks_ms(), master_start)
            if elapsed >= DURATION_MS:
                break
            frame = min(FRAME_COUNT - 1, max(0, elapsed // FRAME_MS))
            if frame != last_rgb:
                rgb.draw_frame(keypad, frame)
                timing["rgb_frames"] += 1
                last_rgb = frame

            # Park a failing/slow OLED and keep the tune on time. Log afterward.
            if pump is not None and (engine.last_skipped or engine.last_lag_ms > 40):
                timing["oled_disabled"] = "midi_lag"
                pump = None
            elapsed = time.ticks_diff(time.ticks_ms(), master_start)
            gap = DURATION_MS - elapsed
            if engine.idx < engine.n_events:
                gap = min(gap, engine._ms_at(engine.idx) - elapsed)
            gap = min(gap, (last_rgb + 1) * FRAME_MS - elapsed)
            if pump is not None:
                try:
                    target = _oled_frame(elapsed)
                    if (not pump.busy and target != last_visual
                            and elapsed - last_render >= OLED_MIN_FRAME_MS
                            and gap > last_blit_ms + 2):
                        before = time.ticks_ms()
                        stream.blit(oled, target)
                        cost = time.ticks_diff(time.ticks_ms(), before)
                        last_blit_ms = max(last_blit_ms, cost)
                        timing["oled_blit_ms"] += cost
                        timing["oled_frames_rendered"] += 1
                        last_visual = target
                        last_render = elapsed
                        pump.begin()
                        continue  # poll MIDI before any bus operation
                    if pump.busy and gap > last_step_ms + 2:
                        before = time.ticks_ms()
                        pump.step()
                        cost = time.ticks_diff(time.ticks_ms(), before)
                        last_step_ms = max(last_step_ms, cost)
                        timing["oled_show_ms"] += cost
                        timing["oled_max_step_ms"] = max(timing["oled_max_step_ms"], cost)
                        if first_step:
                            timing["oled_start_ms"] = elapsed
                            first_step = False
                        if not pump.busy:
                            timing["oled_frames"] += 1
                            timing["oled_last_frame"] = last_visual
                            timing["oled_last_complete_ms"] = time.ticks_diff(time.ticks_ms(), master_start)
                        continue
                except Exception as e:
                    timing["oled_disabled"] = str(e)
                    pump = None
            time.sleep_ms(1)
        timing["music_rgb_ms"] = time.ticks_diff(time.ticks_ms(), master_start)
        timing["presentation_ms"] = timing["music_rgb_ms"]
        timing["oled_ms"] = timing["presentation_ms"] if oled is not None else 0
    finally:
        engine.clear()
        engine.vs = original_player
        _feed(watchdog)
    if last_rgb != FRAME_COUNT - 1:
        rgb.draw_frame(keypad, FRAME_COUNT - 1)
        timing["rgb_frames"] += 1
    timing["midi_note_ons"] = probe.note_ons
    timing["midi_note_offs"] = probe.note_offs
    timing["midi_errors"] = probe.errors
    if pump is not None:
        timing["oled_data_bytes"] = pump.bytes_sent
        timing["oled_transactions"] = pump.transactions
    return timing


def _record_timing(timing):
    global LAST_TIMING
    LAST_TIMING = timing
    try:
        import json
        detail = json.dumps(timing)
        print("INTRO_TIMING", detail)
        import toy_log
        toy_log.event("boot", "intro_timing", detail)
    except Exception as e:
        print("intro timing log failed:", e)


def run(engine, keypad, animations, oled, show=None, watchdog=None,
        prepare_audio=None, audio_guard=None):
    """Run one shared 5.22s presentation. Missing assets use the old fallback.

    show is retained for older callers but never called. audio_guard inhibits
    ordinary OLED traffic; small boot-only transactions use OledPump.
    """
    global LAST_TIMING
    LAST_TIMING = None
    stream = None
    boot_start = time.ticks_ms()
    try:
        _feed(watchdog)
        if engine is None or animations is None:
            raise ValueError("song engine or OLED loader unavailable")
        import startup_rgb as rgb
        if (rgb.FRAME_MS != FRAME_MS or rgb.FRAME_COUNT != FRAME_COUNT
                or rgb.DURATION_MS != DURATION_MS):
            raise ValueError("RGB intro timing mismatch")
        stream = animations.open_stream_path(INTRO_OLBM, fps=1000 / FRAME_MS)
        if stream.n != FRAME_COUNT:
            raise ValueError("OLED intro must have 87 frames")
        if not engine.load([], {}, song_path=INTRO_SEV,
                           on_tick=lambda *args: _feed(watchdog)):
            raise ValueError("missing or invalid " + INTRO_SEV)
        if (engine.n_parts != 4 or engine.length_ms != DURATION_MS
                or engine.n_events < 1):
            raise ValueError("SEV intro must have four parts and last 5220 ms")
        pump = OledPump(oled) if oled is not None else None
        if oled is not None:
            # Validate first read and allocate scratch before music. RAM only.
            stream.blit(oled, 0)
        if prepare_audio is not None:
            prepare_audio()
        _feed(watchdog)
        result = []

        def play():
            result.append(_play(engine, keypad, rgb, stream, oled, pump, watchdog))

        if audio_guard is None:
            play()
        else:
            audio_guard(play)
        timing = result[0]
        timing["startup_total_ms"] = time.ticks_diff(time.ticks_ms(), boot_start)
        _record_timing(timing)
        return True
    except Exception as e:
        if engine is not None:
            engine.clear()
        _warn(e)
        return False
    finally:
        if stream is not None:
            stream.close()
        _feed(watchdog)

