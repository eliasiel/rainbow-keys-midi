"""Four-step Song Maker: two melody rows, kick, snare. No file or OLED I/O in tick."""
import time

# Pads follow the physical grid: 0-3 = beat 0 (all rows), 4-7 = beat 1, etc.
def _pad_at(row, col):
    return col * 4 + row
ROW_NOTES = (76, 72, 36, 38)  # E5, C5, bass drum, acoustic snare
ROW_CHANNELS = (0, 0, 9, 9)
ROW_COLORS = ((0, 180, 255), (255, 180, 0), (255, 40, 0), (180, 0, 255))
BPM = 120
STEP_MS = 60000 // BPM
GATE_MS = 180
SPLASH_MS = 1000

# Live editor coordinates (the full-screen artwork is an entry splash).
MAKER_GRID_X0 = 24
MAKER_GRID_Y0 = 3
MAKER_GRID_CELL_W = 17
MAKER_GRID_CELL_H = 14
MAKER_GRID_FILL_INSET = 3
MAKER_GRID_FILL_W = 9
MAKER_GRID_FILL_H = 6


class SongMaker:
    def __init__(self):
        self.pattern = 0
        self.running = False
        self.column = -1
        self._start = 0
        self._step = -1
        self._off = [None] * 4
        self.oled_dirty = True
        self._splash_until = None
        self._display = None
        self._pump = None
        self._paint_sig = None

    def _release(self, row, player):
        if self._off[row] is not None:
            player.note_off(ROW_NOTES[row], ROW_CHANNELS[row])
            self._off[row] = None

    def _silence(self, player):
        for row in range(4):
            self._release(row, player)

    def enter(self, player, now=0):
        self.pause(player)
        self._splash_until = time.ticks_add(now, SPLASH_MS)
        player.program_change(0, 0)  # piano, independent of the previous mode
        player.program_change(0, 9)  # standard percussion kit

    def pause(self, player):
        self.running = False
        self.column = -1
        self._step = -1
        self._silence(player)
        self.oled_dirty = True

    def leave(self, player):
        self.pause(player)  # preserve the pattern when changing modes
        self._pump = None
        self._display = None
        self._splash_until = None

    def clear(self, player):
        self._silence(player)
        self.pattern = 0
        self._splash_until = None
        self.oled_dirty = True  # keep the clock running while the child rebuilds

    def start(self, now, player, show_splash=False):
        self._silence(player)
        self._splash_until = time.ticks_add(now, SPLASH_MS) if show_splash else None
        self._start = now
        self._step = -1
        self.column = -1
        self.running = True
        self.oled_dirty = True

    def _hit(self, row, now, player):
        self._release(row, player)  # retrigger without leaving an old note-off
        player.note_on(ROW_NOTES[row], 110, ROW_CHANNELS[row])
        self._off[row] = time.ticks_add(now, GATE_MS)

    def press(self, pad, now, player):
        if not 0 <= pad < 16:
            return
        self.pattern ^= 1 << pad
        self._splash_until = None  # a child can start editing immediately
        self.oled_dirty = True
        if not self.running:
            row = pad % 4
            if self.pattern & (1 << pad):
                self._hit(row, now, player)
            else:
                self._release(row, player)

    def tick(self, now, player):
        for row in range(4):
            deadline = self._off[row]
            if deadline is not None and time.ticks_diff(now, deadline) >= 0:
                self._release(row, player)
        if not self.running:
            return
        elapsed = time.ticks_diff(now, self._start)
        if elapsed < 0:
            return
        step = elapsed // STEP_MS
        if step == self._step:
            return
        # Skip missed beats after a stall; never emit a burst of overdue notes.
        self._step = step
        self.column = step % 4
        self._silence(player)
        for row in range(4):
            if self.pattern & (1 << _pad_at(row, self.column)):
                self._hit(row, now, player)

    def busy(self):
        return self.running or any(deadline is not None for deadline in self._off)

    def draw_leds(self, keypad):
        for pad in range(min(16, keypad.get_num_pads())):
            r, g, b = ROW_COLORS[pad % 4]
            selected = bool(self.pattern & (1 << pad))
            current = self.running and pad // 4 == self.column
            if selected:
                shift = 0 if current else 1
                keypad.illuminate(pad, r >> shift, g >> shift, b >> shift)
            else:
                white = 64 if current else 32
                keypad.illuminate(pad, white, white, white)
        keypad.update()

    def _paint_grid_overlay(self, oled):
        for row in range(4):
            for col in range(4):
                pad = _pad_at(row, col)
                x = MAKER_GRID_X0 + col * MAKER_GRID_CELL_W
                y = MAKER_GRID_Y0 + row * MAKER_GRID_CELL_H
                if self.pattern & (1 << pad):
                    oled.fill_rect(
                        x + MAKER_GRID_FILL_INSET,
                        y + MAKER_GRID_FILL_INSET,
                        MAKER_GRID_FILL_W,
                        MAKER_GRID_FILL_H,
                        1,
                    )
                if self.running and col == self.column:
                    oled.rect(x + 1, y + 1, 13, 10, 1)

    def splash_active(self, now):
        return (self._splash_until is not None
                and time.ticks_diff(self._splash_until, now) > 0)

    def _signature(self, now):
        return (self.splash_active(now), self.pattern,
                self.column if self.running else -1)

    def paint(self, oled, now=None):
        """Entry artwork, then the live note grid and beat column."""
        if now is None:
            now = time.ticks_ms()
        if self.splash_active(now):
            try:
                from icons import blit_maker_icon_full
                blit_maker_icon_full(oled)
                return
            except ImportError:
                pass
        oled.fill(0)
        # Two notes, kick and snare identify the rows without reading.
        for y in (12, 26):
            oled.fill_rect(4, y, 6, 5, 1)
            oled.fill_rect(9, y - 9, 2, 11, 1)
            oled.fill_rect(10, y - 9, 6, 2, 1)
        oled.rect(3, 37, 14, 8, 1)
        oled.rect(3, 51, 14, 7, 1)
        oled.line(3, 49, 16, 58, 1)
        for row in range(4):
            for col in range(4):
                oled.rect(MAKER_GRID_X0 + col * MAKER_GRID_CELL_W,
                          MAKER_GRID_Y0 + row * MAKER_GRID_CELL_H, 15, 12, 1)
        self._paint_grid_overlay(oled)
        if self.running and self.column >= 0:
            x = MAKER_GRID_X0 + self.column * MAKER_GRID_CELL_W
            oled.fill_rect(x + 2, 60, 11, 3, 1)
        oled.text("*", 108, 38, 1)
        oled.line(105, 52, 117, 62, 1)
        oled.line(117, 52, 105, 62, 1)

    def display_synced(self, oled, now):
        """Call after a successful silent full-screen push."""
        self.oled_dirty = False
        self._display = oled
        self._paint_sig = self._signature(now)
        try:
            from toy_startup import OledPump
            self._pump = OledPump(oled)
        except (AttributeError, ImportError, MemoryError):
            self._pump = None

    def display_tick(self, oled, now):
        if self._splash_until is not None and not self.splash_active(now):
            self._splash_until = None
            self.oled_dirty = True
        if not self.running or oled is None or self._display is not oled or self._pump is None:
            return
        # Only one short operation between MIDI polls; never a full show().
        gap = STEP_MS - (time.ticks_diff(now, self._start) % STEP_MS)
        for deadline in self._off:
            if deadline is not None:
                gap = min(gap, time.ticks_diff(deadline, now))
        if gap <= 12:
            return
        try:
            if self._pump.busy:
                self._pump.step()
            else:
                sig = self._signature(now)
                if sig != self._paint_sig and gap > 20:
                    self.paint(oled, now)
                    self._paint_sig = sig
                    self._pump.begin()
        except OSError:
            self._pump = None  # a disconnected OLED must not interrupt music


state = SongMaker()
