# Init VS1053 several times — catches a loose SPI dupont.
# Suite: python hw_tests/run.py audio-flaky
from machine import Pin
import time
from config import config
from toy_audio import init_player

TRIES = 8
a = config.audio
ok = 0
for i in range(TRIES):
    try:
        p = init_player(settle_ms=120)
        status = p.read_reg(p.REG_STATUS)
        ver = (status >> 4) & 0x0F
        audata = p.read_reg(p.REG_AUDATA)
        good = ver == 4
        ok += 1 if good else 0
        print("%d: STATUS %s ver %d AUDATA %s %s" % (
            i + 1, hex(status), ver, hex(audata), "ok" if good else "BAD"))
    except Exception as e:
        print("%d: err %s" % (i + 1, e))
    time.sleep_ms(200)

print("")
print("good %d/%d" % (ok, TRIES))
if ok == TRIES:
    print("STABLE")
elif ok:
    print("INTERMITTENT — reseat GP14 SCK / GP15 MOSI / GP16 MISO / GP20 XCS, check 5V+GND")
else:
    print("DEAD — no reply at all; check SPI wires and shield power")
