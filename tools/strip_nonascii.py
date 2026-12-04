"""Rewrite src modules as ASCII-only for MicroPython (OSError 84 / EILSEQ)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src"
FILES = [
    "config.py",
    "ssd1306.py",
    "display.py",
    "sd_card.py",
    "sd_reader.py",
    "rtmidi_plugin.py",
    "midi_parser.py",
    "midi_player.py",
    "midi_sd_browser.py",
    "midi_keypad_demo.py",
    "midi_looper_lcd.py",
    "midi_bar_looper.py",
    "kid_midi_toy.py",
    "song_mode.py",
    "song_engine.py",
    "icons.py",
    "loading.py",
]
REPL = {
    "\u2014": "-",
    "\u2013": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2192": "->",
    "\u00a0": " ",
}


def main():
    for name in FILES:
        path = ROOT / name
        if not path.exists():
            print("missing", name)
            continue
        text = path.read_text(encoding="utf-8")
        orig = text
        for src, dst in REPL.items():
            text = text.replace(src, dst)
        text = "".join(ch if ord(ch) < 128 else "-" for ch in text)
        if text != orig:
            path.write_text(text, encoding="ascii", newline="\n")
            print("FIXED", name)
        else:
            print("ok", name)


if __name__ == "__main__":
    main()
