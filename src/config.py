# Pin Configuration for RGB MIDI Project

#

# VS1053: HW-261 shield on GP14-16 (SoftSPI) + GP20-22, GP26.

# SD: VS1053 shield slot on shared SoftSPI (GP13 CS + GP14-16). HW-125 abandoned.





class SDConfig:

    """VS1053 shield microSD — shared SoftSPI with the codec.

    CS   -> GP13  (shield pin 10)
    SCK  -> GP14  (shield pin 13)  same as VS1053 SCLK
    MOSI -> GP15  (shield pin 11)  same as VS1053 MOSI
    MISO -> GP16  (shield pin 12)  same as VS1053 MISO

    Card in the SHIELD slot (not an external module). FAT32 + /songs/*.sev
    """

    CS = 13

    SCK = 14

    MOSI = 15

    MISO = 16

    SPI_ID = None

    BAUDRATE = 100_000





class LEDConfig:

    """RGB LED configuration."""

    PIN = 16

    COUNT = 8





class MIDIConfig:

    """MIDI UART configuration."""

    UART = 0

    TX = 0

    RX = 1





class VS1053Config:

    """VS1053 on HW-261 shield (verified working pins)."""

    XRESET = 26   # Shield pin 9

    MISO = 16     # Shield pin 12

    MOSI = 15     # Shield pin 11

    SCLK = 14     # Shield pin 13

    DREQ = 22     # Shield pin 1 (DREG)

    XCS = 20      # Shield pin 7

    XDCS = 21     # Shield pin 8





class OLEDConfig:

    """SSD1306 OLED + 4 menu buttons (no clash with Pimoroni RGB Keypad).



    Physical wiring (confirmed):



      SCL -> GP0  (header pin 1, top-left near USB)

      SDA -> GP1  (header pin 2)

      VCC -> 3V3  GND -> GND



    Shield SD CS is GP13. Do not put a menu button or HW-125 on GP13/14/15/16.

    """

    SCL = 0       # GP0 = header pin 1

    SDA = 1       # GP1 = header pin 2

    K1 = 6        # (was GP5 - conflicted with keypad SCL)

    K2 = 2        # DOWN; do not put back on GP7/GP13

    K3 = 8        # (was GP3 - conflicted with keypad INT)

    K4 = 9        # (was GP2, now free again)

    WIDTH = 128

    HEIGHT = 64

    I2C_ADDR = 0x3C

    I2C_FREQ = 50_000  # 50 kHz — 100k on jumpers hangs SoftI2C and mutes MIDI





class Config:

    sd = SDConfig

    led = LEDConfig

    midi = MIDIConfig

    audio = VS1053Config

    oled = OLEDConfig





config = Config()



# False = HW-125 module (GP7/10/11/12). True = VS1053 shield slot (GP13 + GP14-16).

SD_SHARED_BUS = True



# False = release: quiet serial.

# True  = debug: verbose STATUS/I2C/SD/SONGDBG logs.

DEBUG = False



OLED_WATCH = True

OLED_WATCH_INTERVAL_MS = 45000

OLED_SPI_SETTLE_MS = 80

OLED_UI_REFRESH_MS = 0

OLED_WAKE_MS = 0

AUDIO_BOOT_SETTLE_MS = 200

# VS1053 REG_VOL: 0x0000 = max. Each +1 in a byte ≈ −0.5 dB (L in high byte, R in low).
AUDIO_MASTER_VOL = 0x0808

# MIDI CC7 (0–127). Max velocity scale.
MIDI_CC_VOLUME = 100

SD_MOUNT_SETTLE_MS = 100

SD_POST_AUDIO_MS = 0 if not SD_SHARED_BUS else 250

SD_BOOT_MOUNT_BUDGET_MS = 8000

SD_BOOT_MAX_ATTEMPTS = 5

SD_MOUNT_ONCE = True

SD_MOUNT_AT_BOOT = False

# True = Songs from Pico flash /songs (no shared-SPI). False = /sd/songs.
SONGS_ON_FLASH = True
SONGS_ROOT = "/songs"

# --- Band Builder (experimental) -------------------------------------------
# Child builds a song by switching 8 instrument pads on/off over one looping
# 8-bar arrangement (rock_builder / funk_factory / dance_lights .sev on flash).
# BAND_BUILDER = False hides the mode completely (firmware behaves as before).
# Mode pages show only their big icon. After */# picks a new scale/song the
# name is shown on the OLED this long (ms), then the icon returns. 0 = icon only.
OLED_CHANGE_FLASH_MS = 0  # mode screens stay on the icon; no name card over it

BAND_BUILDER = True
# True = Band Builder takes the Easy Loop slot in the mode cycle (Easy Loop code
# stays in the firmware but is no longer reachable). Leave False until the new
# mode is proven on hardware.
BAND_REPLACES_EASY_LOOP = False


