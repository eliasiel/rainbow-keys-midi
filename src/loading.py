# Song-load progress UI for 128x64 SSD1306

def draw_loading(oled, frac):
    """Draw loading bar. frac in 0.0 .. 1.0. Uses only basic framebuf ops."""
    if frac < 0:
        frac = 0.0
    elif frac > 1:
        frac = 1.0
    oled.fill(0)

    pct = int(frac * 100 + 0.5)
    label = "LOAD %d%%" % pct
    # 8px font; center roughly
    x = (128 - len(label) * 8) // 2
    if x < 0:
        x = 0
    oled.text(label, x, 18, 1)

    # Bar outline (blue area of yellow/blue OLEDs)
    oled.rect(8, 28, 112, 12, 1)

    # Fill
    w = int(108 * frac + 0.5)
    if w > 0:
        oled.fill_rect(10, 30, w, 8, 1)

    oled.text("LOADING", 36, 48, 1)


def show_loading(disp, frac, oled_show):
    """Paint loading UI and push to OLED."""
    oled = getattr(disp, "oled", None)
    if oled is None:
        print("loading: oled None")
        return False
    try:
        draw_loading(oled, frac)
        ok = oled_show(disp)
        return bool(ok)
    except Exception as e:
        print("loading draw fail:", e)
        return False
