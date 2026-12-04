# Try legacy shield pins vs external module pins.
import machine
import sd_card as sdcard

TESTS = (
    ("external GP7/10/11/12", 7, 10, 11, 12),
    ("external MISO=GP13", 7, 10, 11, 13),
    ("shield GP13/14/15/16", 13, 14, 15, 16),
)

for label, cs_pin, sck, mosi, miso in TESTS:
    try:
        cs = machine.Pin(cs_pin, machine.Pin.OUT, value=1)
        spi = machine.SoftSPI(
            baudrate=100_000, polarity=0, phase=0,
            sck=machine.Pin(sck), mosi=machine.Pin(mosi), miso=machine.Pin(miso),
        )
        sd = sdcard.SDCard(spi, cs, baudrate=100_000)
        print("OK", label, "sectors", sd.sectors)
    except Exception as e:
        print("fail", label, e)
