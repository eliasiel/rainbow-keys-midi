from machine import Pin, SPI
import os
import sdcard

SPI_ID = 1
SCK_PIN = 10
MOSI_PIN = 11
MISO_PIN = 12
CS_PIN = 13

spi = SPI(
    SPI_ID,
    baudrate=10_000_000,
    polarity=0,
    phase=0,
    sck=Pin(SCK_PIN),
    mosi=Pin(MOSI_PIN),
    miso=Pin(MISO_PIN),
)

cs = Pin(CS_PIN, Pin.OUT)

print("Initializing SD card...")

try:
    sd = sdcard.SDCard(spi, cs)

    print("SD card initialized")
    print("Mounting...")

    os.mount(sd, "/sd")

    print("SD card mounted!")
    print("Files:")

    for file in os.listdir("/sd"):
        print("  ", file)

    with open("/sd/test.txt", "w") as f:
        f.write("Pico SD card test\n")

    print("Write: OK")

    with open("/sd/test.txt", "r") as f:
        print("Read:", f.read())

    os.umount("/sd")
    print("Unmounted successfully")

except Exception as e:
    print("SD TEST FAILED:")
    print(type(e).__name__, e)
