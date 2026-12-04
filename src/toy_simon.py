# Simon Says - 4 center pads on the 4x4 keypad (inner 2x2)
import time
import random

from toy_const import CHANNEL, VELOCITY

# Inner 2x2: pads 5,6,9,10 (easier reach than corners)
SIMON_PADS = (5, 6, 9, 10)
SIMON_RGB = (
    (255, 48, 48),
    (48, 255, 64),
    (48, 96, 255),
    (255, 220, 48),
)
# A bright C-major arpeggio, all on the melody channel.
SIMON_SOUNDS = (
    (60, CHANNEL),   # C
    (64, CHANNEL),   # E
    (67, CHANNEL),   # G
    (72, CHANNEL),   # C high
)

PHASE_WAIT = 0
PHASE_SHOW_ON = 1
PHASE_SHOW_OFF = 2
PHASE_INPUT = 3
PHASE_FAIL = 4
PHASE_WIN = 5

# Easy kid timings (slow flashes + gaps)
PAD_ON_MS = 680
PAD_GAP_MS = 320
ROUND_GAP_MS = 500
FIRST_GAP_MS = 250
FAIL_MS = 1400
WIN_MS = 900
CELEBRATE_MS = 2400
DEMO_PASSES = 2  # show full pattern twice before your turn

_PAD_TO_SLOT = {}
for _si, _p in enumerate(SIMON_PADS):
    _PAD_TO_SLOT[_p] = _si


class SimonGame:
    def __init__(self):
        self.reset()

    def reset(self):
        self.sequence = []
        self.level = 0
        self.input_i = 0
        self.show_i = 0
        self.demo_pass = 0
        self.phase = PHASE_WAIT
        self.phase_until = 0
        self.lit_slot = -1
        self.msg = "Watch!"
        self.best = 0
        self.celebrating = False

    def pad_slot(self, pad):
        return _PAD_TO_SLOT.get(pad, -1)

    def start_round(self, now):
        self.celebrating = False
        self.level += 1
        self.sequence.append(random.randint(0, 3))
        self.input_i = 0
        self.show_i = 0
        self.demo_pass = 0
        self.phase = PHASE_WAIT
        gap = FIRST_GAP_MS if self.level == 1 else ROUND_GAP_MS
        self.phase_until = time.ticks_add(now, gap)
        self.msg = "Watch!"
        self.lit_slot = -1

    def restart(self, now):
        if self.level > 0:
            self.best = max(self.best, self.level)
        self.level = 0
        self.sequence = []
        self.start_round(now)

    def _sound(self, slot):
        if slot < 0 or slot >= len(SIMON_SOUNDS):
            return 60, CHANNEL
        return SIMON_SOUNDS[slot]

    def _note_on(self, player, slot):
        note, ch = self._sound(slot)
        try:
            player.note_on(note, VELOCITY, ch)
        except Exception:
            pass

    def _note_off(self, player, slot):
        if slot < 0:
            return
        note, ch = self._sound(slot)
        try:
            player.note_off(note, ch)
        except Exception:
            pass

    def _show_on(self, now, player):
        slot = self.sequence[self.show_i]
        self.lit_slot = slot
        self.phase = PHASE_SHOW_ON
        self.phase_until = time.ticks_add(now, PAD_ON_MS)
        self._note_on(player, slot)

    def _show_off(self, now, player):
        if self.lit_slot >= 0:
            self._note_off(player, self.lit_slot)
        self.lit_slot = -1
        self.phase = PHASE_SHOW_OFF
        self.phase_until = time.ticks_add(now, PAD_GAP_MS)

    def _begin_input(self):
        self.phase = PHASE_INPUT
        self.msg = "Go!"
        self.input_i = 0
        self.lit_slot = -1

    def _fail(self, now, player):
        if self.lit_slot >= 0:
            self._note_off(player, self.lit_slot)
        self.lit_slot = -1
        if self.level > 1:
            self.best = max(self.best, self.level - 1)
        self.phase = PHASE_FAIL
        self.phase_until = time.ticks_add(now, FAIL_MS)
        self.msg = "Oops!"
        try:
            player.note_on(48, 80, CHANNEL)
        except Exception:
            pass

    def _win(self, now, player):
        if self.lit_slot >= 0:
            self._note_off(player, self.lit_slot)
        self.lit_slot = -1
        self.best = max(self.best, self.level)
        self.phase = PHASE_WIN
        self.celebrating = self.level > 0 and self.level % 5 == 0
        duration = CELEBRATE_MS if self.celebrating else WIN_MS
        self.phase_until = time.ticks_add(now, duration)
        self.msg = "Amazing!" if self.celebrating else "Nice!"

    def tick(self, now, player):
        if self.phase == PHASE_FAIL:
            if time.ticks_diff(now, self.phase_until) >= 0:
                try:
                    player.note_off(48, CHANNEL)
                except Exception:
                    pass
                self.level = 0
                self.sequence = []
                self.start_round(now)
            return True

        if self.phase == PHASE_WIN:
            if time.ticks_diff(now, self.phase_until) >= 0:
                self.start_round(now)
            return True

        if self.phase == PHASE_INPUT:
            return self.lit_slot >= 0

        # Still waiting for phase timer (deadline in the future)?
        if time.ticks_diff(now, self.phase_until) < 0:
            return self.lit_slot >= 0

        if self.phase == PHASE_WAIT:
            self._show_on(now, player)
            return True

        if self.phase == PHASE_SHOW_ON:
            self._show_off(now, player)
            return True

        if self.phase == PHASE_SHOW_OFF:
            self.show_i += 1
            if self.show_i >= len(self.sequence):
                self.demo_pass += 1
                if self.demo_pass < DEMO_PASSES:
                    self.show_i = 0
                    self.phase = PHASE_WAIT
                    self.phase_until = time.ticks_add(now, ROUND_GAP_MS // 2)
                    self.msg = "Again!"
                    self.lit_slot = -1
                    return True
                self._begin_input()
                return True
            self._show_on(now, player)
            return True

        return False

    def on_press(self, pad, player):
        if self.phase in (PHASE_WIN, PHASE_FAIL):
            return False
        slot = self.pad_slot(pad)
        if slot < 0:
            return False
        if self.phase != PHASE_INPUT:
            # Corner tap during demo - flash pad + hint (not an error)
            self.lit_slot = slot
            self._note_on(player, slot)
            self.msg = "Wait!"
            return True
        self.lit_slot = slot
        self._note_on(player, slot)

        if slot != self.sequence[self.input_i]:
            self._fail(time.ticks_ms(), player)
            return True

        self.input_i += 1
        if self.input_i >= len(self.sequence):
            self._win(time.ticks_ms(), player)
        else:
            self.msg = "%d/%d" % (self.input_i, len(self.sequence))
        return True

    def on_release(self, pad, player):
        slot = self.pad_slot(pad)
        if slot < 0:
            return
        if self.lit_slot != slot:
            return
        self._note_off(player, slot)
        self.lit_slot = -1

    def draw_leds(self, keypad, now):
        if keypad is None:
            return
        n = keypad.get_num_pads()

        if self.phase == PHASE_WIN and self.celebrating:
            elapsed = CELEBRATE_MS - time.ticks_diff(self.phase_until, now)
            frame = max(0, elapsed) // 100
            # A spinning color chase, then gold/white victory sparkles.
            # Keep the twelve surrounding pads white throughout.
            for i in range(n):
                keypad.illuminate(i, 255, 255, 255)
            for si, pad in enumerate(SIMON_PADS):
                if elapsed < 1600:
                    r, g, b = SIMON_RGB[(si + frame) % 4]
                    if si != frame % 4:
                        r, g, b = r >> 2, g >> 2, b >> 2
                elif (frame + si) % 2:
                    r, g, b = 255, 180, 20
                else:
                    r, g, b = 255, 255, 255
                keypad.illuminate(pad, r, g, b)
            keypad.update()
            return

        if self.phase == PHASE_FAIL:
            on = ((now // 110) & 1) == 0
            for i in range(n):
                keypad.illuminate(i, 255, 255, 255)
            for pad in SIMON_PADS:
                if on:
                    keypad.illuminate(pad, 255, 30, 30)
                else:
                    keypad.illuminate(pad, 50, 0, 0)
            keypad.update()
            return

        for i in range(n):
            if i not in SIMON_PADS:
                keypad.illuminate(i, 255, 255, 255)

        for si, pad in enumerate(SIMON_PADS):
            r, g, b = SIMON_RGB[si]
            if self.lit_slot == si:
                keypad.illuminate(pad, r, g, b)
            elif self.phase == PHASE_INPUT:
                keypad.illuminate(pad, r >> 1, g >> 1, b >> 1)
            else:
                keypad.illuminate(pad, r >> 2, g >> 2, b >> 2)
        keypad.update()


_game = SimonGame()


def enter(now):
    _game.reset()
    _game.start_round(now)


def restart(now):
    _game.restart(now)


def tick(now, player):
    return _game.tick(now, player)


def on_press(pad, player):
    return _game.on_press(pad, player)


def on_release(pad, player):
    _game.on_release(pad, player)


def draw_leds(keypad, now):
    _game.draw_leds(keypad, now)


def ui_state():
    return _game.level, _game.msg, _game.best
