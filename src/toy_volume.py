"""Non-blocking C/F hold controls for MIDI volume."""
import time

PADS = (12, 15)  # Hex labels C and F on the keypad.
HOLD_MS = 600
REPEAT_MS = 250
STEP = 5


class VolumeHold:
    def __init__(self):
        self.started = [None, None]
        self.next_at = [None, None]

    def poll(self, buttons, now):
        both = all(buttons & (1 << pad) for pad in PADS)
        delta = 0
        for slot, pad in enumerate(PADS):
            if both or not buttons & (1 << pad):
                self.started[slot] = self.next_at[slot] = None
                continue
            if self.started[slot] is None:
                self.started[slot] = now
                self.next_at[slot] = time.ticks_add(now, HOLD_MS)
            elif time.ticks_diff(now, self.next_at[slot]) >= 0:
                delta = -STEP if slot == 0 else STEP
                self.next_at[slot] = time.ticks_add(now, REPEAT_MS)
        return delta
