"""Load a single 128x64 MONO_VLSB song card while audio is stopped."""
import framebuf

ROOT = "/song_art"


def paint(oled, name):
    slug = name.rsplit("/", 1)[-1]
    if slug.lower().endswith(".sev"):
        slug = slug[:-4]
    slug = slug.lower().replace(" ", "_")
    if not slug or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in slug):
        return False
    try:
        with open(ROOT + "/" + slug + ".bin", "rb") as f:
            data = bytearray(1024)
            if f.readinto(data) != 1024 or f.read(1):
                return False
        oled.blit(framebuf.FrameBuffer(data, 128, 64, framebuf.MONO_VLSB), 0, 0)
        return True
    except (OSError, MemoryError):
        return False
