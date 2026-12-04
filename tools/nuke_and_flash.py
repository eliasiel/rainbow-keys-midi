# Nuke + reflash Pico Plus 2 + upload MIDI SD browser files
# Tries software bootloader (no BOOTSEL). Falls back to waiting for UF2 drive.
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UF2_DIR = ROOT / "uf2"
NUKE = UF2_DIR / "flash_nuke.uf2"
FW = UF2_DIR / "rpi_pico2_w-v1.26.1-micropython.uf2"
# Prefer live COM5/COM3 auto-detect after flash
PORTS = ["COM5", "COM3"]
PORT = "COM5"

UPLOAD = [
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
]


def run(args, timeout=120):
    print("+", " ".join(args))
    return subprocess.run(args, timeout=timeout)


def find_uf2_drive():
    # Windows: look for RPI-RP2 / RP2350 volume labels
    import string
    for letter in string.ascii_uppercase:
        root = "%s:\\" % letter
        if not os.path.isdir(root):
            continue
        try:
            names = os.listdir(root)
        except OSError:
            continue
        # UF2 bootloader always has INFO_UF2.TXT
        if "INFO_UF2.TXT" in names:
            return root
    return None


def wait_uf2(seconds=60):
    print("Waiting for UF2 drive (INFO_UF2.TXT)...")
    t0 = time.time()
    while time.time() - t0 < seconds:
        d = find_uf2_drive()
        if d:
            print("Found UF2 drive:", d)
            return d
        time.sleep(0.5)
    return None


def wait_com(seconds=90):
    global PORT
    print("Waiting for serial (tried: %s)..." % ", ".join(PORTS))
    t0 = time.time()
    while time.time() - t0 < seconds:
        for p in PORTS:
            r = run(
                [sys.executable, "-m", "mpremote", "connect", p, "exec", "print(1)"],
                timeout=15,
            )
            if r.returncode == 0:
                PORT = p
                print("Using", PORT)
                return True
        time.sleep(2)
    return False


def copy_uf2(src, drive):
    dest = os.path.join(drive, src.name)
    print("Copying", src.name, "->", dest)
    shutil.copy2(str(src), dest)
    # Drive usually disconnects after copy; ignore errors on flush
    time.sleep(1)


def enter_bootloader():
    print("Trying software bootloader via mpremote...")
    for p in PORTS:
        r = run(
            [sys.executable, "-m", "mpremote", "connect", p, "bootloader"],
            timeout=20,
        )
        if r.returncode == 0:
            return True
    return False


def upload_all():
    src = ROOT / "src"
    for name in UPLOAD:
        path = src / name
        if not path.exists():
            print("MISSING", path)
            return False
        # LF normalize via temp
        text = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        tmp = ROOT / "tools" / ("_up_" + name)
        tmp.write_bytes(text)
        ok = False
        for attempt in range(1, 5):
            r = run(
                [sys.executable, "-m", "mpremote", "connect", PORT, "cp", str(tmp), ":" + name],
                timeout=120,
            )
            if r.returncode == 0:
                ok = True
                break
            print("retry", attempt, name)
            time.sleep(2)
        tmp.unlink(missing_ok=True)
        if not ok:
            print("FAILED", name)
            return False
    return True


def main():
    if not NUKE.exists() or not FW.exists():
        print("Missing UF2 files in", UF2_DIR)
        return 1

    print("=== 1) Enter bootloader ===")
    drive = find_uf2_drive()
    if not drive:
        # Try serial bootloader if COM responds
        if enter_bootloader():
            drive = wait_uf2(45)
        else:
            print()
            print("COM3 not usable for software bootloader.")
            print("Unplug Pico, hold BOOTSEL, plug in — OR unplug/replug and re-run this script.")
            print("Waiting 90s for UF2 drive anyway...")
            drive = wait_uf2(90)
    if not drive:
        print("No UF2 drive found. Abort.")
        return 1

    print("=== 2) Nuke flash ===")
    copy_uf2(NUKE, drive)
    # After nuke, bootloader remounts empty
    time.sleep(3)
    drive = wait_uf2(60)
    if not drive:
        print("UF2 drive did not return after nuke. Abort.")
        return 1

    print("=== 3) Flash MicroPython ===")
    copy_uf2(FW, drive)
    time.sleep(5)

    print("=== 4) Wait for MicroPython REPL ===")
    if not wait_com(90):
        print("COM3 did not come back. Unplug/replug USB, then re-run upload only.")
        return 1

    print("=== 5) Upload project files ===")
    if not upload_all():
        return 1

    print()
    print("OK - run:")
    print("  python -m mpremote connect COM3 run src/midi_sd_browser.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
