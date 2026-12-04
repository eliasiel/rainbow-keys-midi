# Drive piano-scale notes for 60s and watch the chip. No key recover.
import time
from toy_audio import init_player, all_notes_off
from toy_chords import CHORDS

try:
    from machine import WDT
    _wdt = WDT(timeout=8388)
    _wdt.feed()
except Exception:
    _wdt = None

log = open("/one_min.txt", "w")


def _out(msg):
    print(msg)
    log.write(msg + "\n")
    log.flush()


def run():
    p = init_player(settle_ms=200)
    notes = [c[0] for c in CHORDS]
    _out("START notes %d DREQ %d" % (len(notes), p.dreq.value()))
    t0 = time.ticks_ms()
    n = 0
    dead = None
    while time.ticks_diff(time.ticks_ms(), t0) < 60000:
        if _wdt is not None:
            _wdt.feed()
        note = notes[n % len(notes)]
        d_before = p.dreq.value()
        p.note_on(note, 110)
        time.sleep_ms(200)
        p.note_off(note)
        time.sleep_ms(80)
        n += 1
        if n % 4 != 0:
            continue
        ms = time.ticks_diff(time.ticks_ms(), t0)
        st = p.read_reg(p.REG_STATUS)
        au = p.read_reg(p.REG_AUDATA)
        vol = p.read_reg(p.REG_VOL)
        d_after = p.dreq.value()
        _out(
            "%5d n=%3d DREQ %d->%d STATUS %s AUDATA %s VOL %s"
            % (ms, n, d_before, d_after, hex(st), hex(au), hex(vol))
        )
        ver = (st >> 4) & 0x0F
        if st in (0, 0xFFFF) or ver != 4:
            dead = ms
            _out("SCI DEAD at %d" % ms)
            break
        if au in (0, 0xFFFF):
            dead = ms
            _out("AUDATA DEAD at %d" % ms)
            break
    all_notes_off(p)
    _out("DONE notes %d dead_at %s" % (n, dead))


try:
    run()
except Exception as e:
    _out("EXC %s" % e)
finally:
    log.close()
