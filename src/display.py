# OLED Display Driver
# SSD1306 I2C OLED with keypad buttons

from machine import Pin, SoftI2C
import time
from config import config, DEBUG

try:
    import ssd1306
except ImportError:
    print("ERROR: ssd1306 module not found!")
    print("Upload ssd1306.py to your Pico")
    ssd1306 = None


try:
    import oled_watch
except ImportError:
    oled_watch = None


def _dbg(*args):
    if DEBUG:
        print(*args)


def _make_soft_i2c(sda, scl, hz):
    """SoftI2C with a clock-stretch timeout so a stuck SDA/SCL cannot freeze MIDI."""
    try:
        return SoftI2C(scl=Pin(scl), sda=Pin(sda), freq=hz, timeout=5000)
    except TypeError:
        return SoftI2C(scl=Pin(scl), sda=Pin(sda), freq=hz)


def _oled_pin_candidates():
    """Only the wired pair. Extra buses (GP10/11, swap) can hang SoftI2C.scan()."""
    return [(config.oled.SDA, config.oled.SCL)]


def _scan_looks_valid(devices):
    """True when scan looks like a real SSD1306, not floating-line garbage."""
    if not devices or len(devices) > 3:
        return False
    addrs = set(devices)
    if not (config.oled.I2C_ADDR in addrs or 0x3D in addrs):
        return False
    extras = addrs - {config.oled.I2C_ADDR, 0x3D}
    return len(extras) <= 1


def _probe_oled_i2c():
    """Find SoftI2C pins where SSD1306 answers. Returns (i2c, sda, scl, devices) or Nones."""
    addr = config.oled.I2C_ADDR
    hz = getattr(config.oled, "I2C_FREQ", 100_000)
    ghost = None
    for sda, scl in _oled_pin_candidates():
        i2c = None
        try:
            i2c = _make_soft_i2c(sda, scl, hz)
            time.sleep_ms(15)
            devices = i2c.scan()
            if _scan_looks_valid(devices):
                print("OLED found on SDA=GP%d SCL=GP%d scan=%s"
                      % (sda, scl, [hex(d) for d in devices]))
                return i2c, sda, scl, devices
            if len(devices) > 3 and addr in devices:
                ghost = (sda, scl, len(devices))
        except Exception as e:
            _dbg("OLED probe GP%d/GP%d:", sda, scl, e)
        if i2c is not None:
            try:
                i2c.stop()
            except OSError:
                pass
    tried = ", ".join("GP%d/GP%d" % (a, b) for a, b in _oled_pin_candidates())
    if ghost is not None:
        print("OLED ghost bus on GP%d/GP%d (%d false addrs) — reseat SDA/SCL/VCC"
              % (ghost[0], ghost[1], ghost[2]))
    else:
        print("OLED not found (%s). GP10=header pin 14, GP11=pin 15." % tried)
    return None, None, None, []


class Display:
    """OLED Display with menu buttons (K1-K4)."""
    
    def __init__(self):
        """Initialize OLED display and buttons."""
        self.oled = None
        self.width = config.oled.WIDTH
        self.height = config.oled.HEIGHT
        self._oled_sda = config.oled.SDA
        self._oled_scl = config.oled.SCL

        i2c, sda, scl, devices = _probe_oled_i2c()
        self.i2c = i2c
        if sda is not None:
            self._oled_sda = sda
            self._oled_scl = scl
        elif i2c is None:
            # No dummy bus — bit-bang on a dead line hangs the whole toy.
            self.i2c = None
            devices = []
        else:
            devices = []
        
        if devices:
            _dbg("I2C devices found: %s" % [hex(d) for d in devices])
        else:
            _dbg("WARNING: No I2C devices found!")
        
        # Initialize OLED (retry - SoftI2C on jumpers can NACK on first try)
        if ssd1306 and devices:
            last_err = None
            for attempt in range(5):
                try:
                    time.sleep_ms(50 + attempt * 50)
                    self.oled = ssd1306.SSD1306_I2C(
                        self.width,
                        self.height,
                        self.i2c,
                        addr=config.oled.I2C_ADDR)
                    time.sleep_ms(20)
                    self.clear()
                    _dbg("OLED initialized: %dx%d" % (self.width, self.height))
                    last_err = None
                    break
                except Exception as e:
                    last_err = e
                    self.oled = None
                    _dbg("OLED init try %d: %s" % (attempt + 1, e))
            if last_err is not None:
                print("OLED init failed: %s" % last_err)
                if oled_watch is not None:
                    oled_watch.event("init_fail", str(last_err))

        self._oled_retry_at = 0
        
        # Initialize buttons (active LOW with pull-up).
        # K1 = silk DOWN, K2 = silk UP (GP6 / GP2).
        self.btn_up = Pin(config.oled.K1, Pin.IN, Pin.PULL_UP)
        self.btn_down = Pin(config.oled.K2, Pin.IN, Pin.PULL_UP)
        self.btn_star = Pin(config.oled.K4, Pin.IN, Pin.PULL_UP)   # *
        self.btn_hash = Pin(config.oled.K3, Pin.IN, Pin.PULL_UP)   # #
        # Aliases kept for older demos that still say LEFT/RIGHT
        self.btn_left = self.btn_star
        self.btn_right = self.btn_hash

        _dbg(
            "Buttons: UP=GP%d, DOWN=GP%d, *=GP%d, #=GP%d"
            % (config.oled.K1, config.oled.K2, config.oled.K4, config.oled.K3)
        )

    def revive_oled(self):
        """Re-init OLED after SoftI2C timeout blanked it. Returns True if live."""
        _dbg("OLEDDBG revive_oled enter oled=%s" % (self.oled is not None))
        if self.oled is not None:
            try:
                self.oled.poweron()
                _dbg("OLEDDBG revive: already live, poweron ok")
                return True
            except Exception as e:
                _dbg("OLEDDBG revive: poweron fail, drop:", e)
                self.oled = None
        if ssd1306 is None:
            _dbg("OLEDDBG revive: no ssd1306 module")
            return False
        try:
            try:
                if self.i2c is not None:
                    self.i2c.stop()
            except Exception as e:
                _dbg("OLEDDBG revive: i2c.stop:", e)
            time.sleep_ms(20)
            i2c, sda, scl, devices = _probe_oled_i2c()
            if i2c is None:
                self.i2c = None
                self.oled = None
                return False
            self.i2c = i2c
            self._oled_sda = sda
            self._oled_scl = scl
            addr = config.oled.I2C_ADDR
            time.sleep_ms(20)
            self.oled = ssd1306.SSD1306_I2C(
                self.width, self.height, self.i2c, addr=addr)
            try:
                self.oled.poweron()
                self.oled.contrast(255)
            except Exception as e:
                _dbg("OLEDDBG revive poweron/contrast:", e)
            self.clear()
            self._oled_retry_at = 0
            _dbg("OLED revived")
            if oled_watch is not None:
                oled_watch.revive(True, self, where="revive_oled")
            return True
        except Exception as e:
            self.oled = None
            print("OLED revive fail:", e)
            if oled_watch is not None:
                oled_watch.revive(False, self, where="revive_oled")
            return False

    def keep_alive(self):
        """Call from main loop: retry OLED a few seconds after it drops."""
        if self.oled is not None:
            return True
        now = time.ticks_ms()
        if self._oled_retry_at == 0:
            self._oled_retry_at = time.ticks_add(now, 1500)
            _dbg("OLEDDBG keep_alive: schedule retry in 1500ms")
            return False
        if time.ticks_diff(now, self._oled_retry_at) < 0:
            return False
        _dbg("OLEDDBG keep_alive: retrying revive now")
        self._oled_retry_at = time.ticks_add(now, 3000)
        ok = self.revive_oled()
        if oled_watch is not None and not ok:
            last = getattr(self, "_oled_fail_log_at", 0)
            if last == 0 or time.ticks_diff(now, last) >= 30000:
                self._oled_fail_log_at = now
                oled_watch.event("keep_alive_fail", disp=self)
        return ok
    
    # =========================================================================
    # Display Methods
    # =========================================================================
    
    def clear(self):
        """Clear the display."""
        if self.oled:
            try:
                self.oled.fill(0)
                self.oled.show()
            except OSError as e:
                print("OLED clear fail:", e, "errno=", getattr(e, "errno", "?"))
                if oled_watch is not None:
                    oled_watch.drop("clear_fail", self, errno=getattr(e, "errno", None),
                                    where="clear")
                self.oled = None
    
    def fill(self, color=1):
        """Fill display with color (0=black, 1=white)."""
        if self.oled:
            self.oled.fill(color)
    
    def show(self):
        """Update the display."""
        if self.oled:
            self.oled.show()
    
    def text(self, text, x=0, y=0, color=1):
        """Draw text at position."""
        if self.oled:
            self.oled.text(text, x, y, color)
    
    def pixel(self, x, y, color=1):
        """Set a pixel."""
        if self.oled:
            self.oled.pixel(x, y, color)
    
    def line(self, x0, y0, x1, y1, color=1):
        """Draw a line."""
        if self.oled:
            # Simple Bresenham line algorithm
            dx = abs(x1 - x0)
            dy = abs(y1 - y0)
            sx = 1 if x0 < x1 else -1
            sy = 1 if y0 < y1 else -1
            err = dx - dy
            
            while True:
                self.oled.pixel(x0, y0, color)
                if x0 == x1 and y0 == y1:
                    break
                e2 = 2 * err
                if e2 > -dy:
                    err -= dy
                    x0 += sx
                if e2 < dx:
                    err += dx
                    y0 += sy
    
    def rect(self, x, y, w, h, color=1, fill=False):
        """Draw a rectangle."""
        if self.oled:
            if fill:
                for i in range(h):
                    for j in range(w):
                        self.oled.pixel(x + j, y + i, color)
            else:
                # Top and bottom
                for i in range(w):
                    self.oled.pixel(x + i, y, color)
                    self.oled.pixel(x + i, y + h - 1, color)
                # Left and right
                for i in range(h):
                    self.oled.pixel(x, y + i, color)
                    self.oled.pixel(x + w - 1, y + i, color)
    
    def center_text(self, text, y=None):
        """Draw centered text."""
        if self.oled:
            # Each char is 8 pixels wide
            x = (self.width - len(text) * 8) // 2
            if y is None:
                y = (self.height - 8) // 2
            self.text(text, x, y)
    
    def print_lines(self, lines, start_y=0):
        """Print multiple lines of text."""
        if self.oled:
            for i, line in enumerate(lines):
                self.text(str(line), 0, start_y + i * 10)
    
    # =========================================================================
    # Button Methods
    # =========================================================================
    
    def read_buttons(self):
        """Read all button states.
        Returns dict with button states (True = pressed).
        Buttons are active LOW. Keys: UP, DOWN, *, # (plus LEFT/RIGHT aliases).
        """
        star = not self.btn_star.value()
        hash_ = not self.btn_hash.value()
        return {
            "UP": not self.btn_up.value(),
            "DOWN": not self.btn_down.value(),
            "*": star,
            "#": hash_,
            "LEFT": star,
            "RIGHT": hash_,
        }
    
    # Long press threshold in milliseconds
    LONG_PRESS_MS = 600
    DEBOUNCE_MS = 20
    
    def wait_button(self, timeout_ms=None, detect_long=False):
        """Wait for any button press.
        
        Args:
            timeout_ms: Optional timeout in ms, returns None if exceeded
            detect_long: If True, returns (button, is_long_press) tuple
            
        Returns:
            If detect_long=False: button name ('UP', 'DOWN', 'LEFT', 'RIGHT') or None
            If detect_long=True: (button_name, is_long_press) tuple or (None, False)
        """
        start = time.ticks_ms()
        btn_map = {
            "UP": self.btn_up,
            "DOWN": self.btn_down,
            "*": self.btn_star,
            "#": self.btn_hash,
            "LEFT": self.btn_star,
            "RIGHT": self.btn_hash,
        }
        while True:
            buttons = self.read_buttons()
            for name, pressed in buttons.items():
                if pressed:
                    time.sleep_ms(self.DEBOUNCE_MS)  # Quick debounce
                    if not btn_map[name].value() == 0:  # False trigger
                        continue
                    
                    if not detect_long:
                        # Fast path: return immediately, don't wait for release
                        # Wait briefly for release to prevent repeat
                        while btn_map[name].value() == 0:
                            time.sleep_ms(5)
                        return name
                    
                    # Long press detection: measure hold time
                    press_start = time.ticks_ms()
                    while btn_map[name].value() == 0:
                        if time.ticks_diff(time.ticks_ms(), press_start) >= self.LONG_PRESS_MS:
                            # Long press detected - return immediately!
                            return (name, True)
                        time.sleep_ms(5)
                    
                    # Released before long press threshold
                    return (name, False)
            
            if timeout_ms and time.ticks_diff(time.ticks_ms(), start) > timeout_ms:
                return (None, False) if detect_long else None
            
            time.sleep_ms(5)  # Fast polling
    
    def wait_button_long(self, timeout_ms=None):
        """Wait for button with long press detection.
        
        Returns:
            (button_name, is_long_press) tuple
            Long press on RIGHT (K4) typically means EXIT
        """
        return self.wait_button(timeout_ms, detect_long=True)
    
    def is_pressed(self, button):
        """Check if specific button is pressed.
        button: 'UP', 'DOWN', '*', '#', or LEFT/RIGHT aliases
        """
        btn_map = {
            "UP": self.btn_up,
            "DOWN": self.btn_down,
            "*": self.btn_star,
            "#": self.btn_hash,
            "LEFT": self.btn_star,
            "RIGHT": self.btn_hash,
            "STAR": self.btn_star,
            "HASH": self.btn_hash,
        }
        key = button if button in ("*", "#") else button.upper()
        btn = btn_map.get(key)
        if btn:
            return not btn.value()
        return False
    
    # =========================================================================
    # Convenience Methods
    # =========================================================================
    
    def show_message(self, title, message="", duration_ms=2000):
        """Show a message with title."""
        self.clear()
        self.center_text(title, 20)
        if message:
            self.center_text(message, 40)
        self.show()
        if duration_ms:
            time.sleep_ms(duration_ms)
    
    def show_menu(self, title, options, selected=0):
        """Show a menu and return selected option."""
        while True:
            self.fill(0)
            self.text(title, 0, 0)
            self.line(0, 10, self.width, 10)
            
            # Show options (max 5 visible)
            start_idx = max(0, selected - 2)
            for i, opt in enumerate(options[start_idx:start_idx + 5]):
                y = 14 + i * 10
                idx = start_idx + i
                if idx == selected:
                    self.rect(0, y - 1, self.width, 10, 1, fill=True)
                    self.text(f"> {opt}", 0, y, 0)
                else:
                    self.text(f"  {opt}", 0, y)
            
            self.show()
            
            # Wait for button
            btn = self.wait_button()
            if btn == 'UP':
                selected = (selected - 1) % len(options)
            elif btn == 'DOWN':
                selected = (selected + 1) % len(options)
            elif btn == 'LEFT':  # Back/Cancel
                return -1
            elif btn == 'RIGHT':  # Select
                return selected
    
    def show_progress(self, title, percent):
        """Show a progress bar."""
        self.fill(0)
        self.center_text(title, 10)
        
        # Progress bar
        bar_w = 100
        bar_h = 16
        bar_x = (self.width - bar_w) // 2
        bar_y = 30
        
        self.rect(bar_x, bar_y, bar_w, bar_h)
        fill_w = int((bar_w - 4) * percent / 100)
        if fill_w > 0:
            self.rect(bar_x + 2, bar_y + 2, fill_w, bar_h - 4, 1, fill=True)
        
        self.center_text(f"{percent}%", 52)
        self.show()


# =============================================================================
# Test
# =============================================================================
if __name__ == "__main__":
    print("=" * 40)
    print("  OLED Display Test")
    print("=" * 40)
    
    display = Display()
    
    # Show welcome
    display.show_message("OLED Test", "Press any button")
    
    # Button test
    display.clear()
    display.text("Button Test", 0, 0)
    display.text("Press buttons...", 0, 20)
    display.text("RIGHT to exit", 0, 50)
    display.show()
    
    while True:
        buttons = display.read_buttons()
        
        display.fill(0)
        display.text("Button Test", 0, 0)
        
        y = 15
        for name, pressed in buttons.items():
            status = "PRESSED" if pressed else "-"
            display.text(f"{name}: {status}", 0, y)
            y += 12
        
        display.text("RIGHT to exit", 0, 54)
        display.show()
        
        if buttons['RIGHT']:
            break
        
        time.sleep_ms(50)
    
    display.show_message("Done!", "", 1000)
    display.clear()

