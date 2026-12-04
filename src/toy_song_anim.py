"""Autonomous SSD1306 song animation: no tick, rendering or display I/O during music.

Only prepare() before the first note and stop() after all parts stop touch the
OLED. The controller scrolls the preloaded notes/stars itself. A persistent
pending marker disables the feature after an interrupted/failed session.
"""
import os
import gc

try:
    from config import SONG_PLAY_ANIMATION
except ImportError:
    SONG_PLAY_ANIMATION = False

DISABLE_FILE = "/disable_song_animation"
PENDING_FILE = "/song_animation_pending"


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError as error:
        if error.args and error.args[0] == 2:
            return False
        return True  # fail closed if storage cannot be checked


def paint(oled):
    """Loopable music-note and sparkle strip; top two pages stay stationary."""
    oled.fill(0)
    # Fixed icon header (no reading needed).
    for x, y in ((48, 9), (65, 7)):
        oled.fill_rect(x, y, 6, 4, 1)
        oled.fill_rect(x + 5, 1, 2, y + 1, 1)
    oled.line(53, 1, 71, 1, 1)
    for x, y in ((6, 40), (37, 54), (73, 35), (106, 51)):
        oled.fill_rect(x, y, 7, 4, 1)
        oled.fill_rect(x + 6, y - 16, 2, 18, 1)
        oled.line(x + 7, y - 16, x + 13, y - 12, 1)
        oled.line(x + 7, y - 15, x + 13, y - 11, 1)
    for x, y, radius in ((22, 25, 3), (55, 43, 2), (92, 58, 3), (122, 24, 2)):
        oled.line(x - radius, y, x + radius, y, 1)
        oled.line(x, y - radius, x, y + radius, 1)
    for x, y in ((3, 58), (31, 33), (62, 21), (85, 46), (119, 62)):
        oled.fill_rect(x, y, 1, 1, 1)


class SongAnimation:
    def __init__(self, enabled=SONG_PLAY_ANIMATION,
                 disabled_file=DISABLE_FILE, pending_file=PENDING_FILE):
        self.enabled = enabled
        self.disabled_file = disabled_file
        self.pending_file = pending_file
        self.active = False
        self.blocked = False
        self.reason = ""
        self.oled = None
        self.disp = None

    def prepare(self, disp, engine):
        # Never perform a storage check, allocation or OLED operation mid-song.
        if engine is None or engine.any_active():
            return False
        if not self.enabled or self.blocked or self.active:
            return False
        if _exists(self.disabled_file) or _exists(self.pending_file):
            self.reason = "disabled by rollback/recovery marker"
            return False
        oled = getattr(disp, "oled", None)
        if (oled is None or getattr(oled, "width", 0) != 128
                or getattr(oled, "height", 0) != 64
                or getattr(oled, "SONG_SCROLL_GUARD", False) is not True
                or not hasattr(oled, "write_cmd") or not hasattr(oled, "i2c")):
            self.reason = "compatible OLED unavailable"
            return False
        self.oled, self.disp = oled, disp
        try:
            # Written while silent. An unexpected reset leaves this behind.
            with open(self.pending_file, "w") as marker:
                marker.write("Disable animation after an interrupted session.\n")
            marker = None
            oled._song_scroll_active = False
            oled.write_cmd(0x2E)  # stop before rewriting display RAM
            paint(oled)
            oled.show()
            # Left, pages 2..7, one pixel per 5 display frames. SSD1306 datasheet
            # section 10.2.1: dummy 00, start page, interval, end page, 00, FF.
            for command in (0x27, 0x00, 0x02, 0x00, 0x07, 0x00, 0xFF, 0x2F):
                oled.write_cmd(command)
            oled._song_scroll_active = True
            self.active = True
            self.reason = ""
            gc.collect()  # discard setup/marker garbage BEFORE the count-in
            return True
        except Exception as error:
            self.reason = "setup failed: " + str(error)
            self.blocked = True
            self._restore()  # still silent; retain marker for safe next boot
            return False

    def _restore(self):
        try:
            # Bypass the driver's playback guard only AFTER MIDI has stopped.
            self.oled.i2c.writeto(self.oled.addr, b"\x00\x2e")
            self.oled._song_scroll_active = False
            self.oled.show()  # datasheet requires RAM rewrite after 2Eh
            return True
        except Exception:
            if self.disp is not None:
                self.disp.oled = None  # normal silent recovery will re-init it
            self.blocked = True
            return False
        finally:
            self.active = False

    def stop(self, engine=None):
        if not self.active:
            return True
        if engine is not None and engine.any_active():
            return False  # no cleanup traffic is allowed while notes play
        if not self._restore():
            self.reason = "cleanup failed; disabled until recovery"
            return False
        try:
            os.remove(self.pending_file)
        except OSError:
            pass  # leaving a marker behind safely disables the next session
        return True


state = SongAnimation()
