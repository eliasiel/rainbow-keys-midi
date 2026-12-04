# Hardware fatal error numbers

The boot probe (`src/hw_startup_test.py`) runs on **every startup**.  
On **FAIL** the toy stops, the RGB keypad shows the code, and the OLED (if it works) shows `FATAL Enn`.

**LED:** the first **N** pads light **red**. N is the error number.  
Example: **8 red pads** = **E08**.

Hold **\*** ~2 s to reboot after you reseat the jumper.

Full text report: `/hw_probe.txt` on the Pico.

| Code | LED pads | Meaning | Reseat / check |
|------|----------|---------|----------------|
| **E01** | 1 | Two *real* functions share one GPIO (not leftover aliases) | Fix `config.py` wiring |
| **E02** | 2 | Pico cannot init that GPIO | Pin number / short |
| **E03** | 3 | OLED I2C empty or no `0x3c` | **SCL GP0**, **SDA GP1**, VCC 3V3, GND |
| **E04** | 4 | OLED `i2c.scan()` threw | SCL/SDA short or SoftI2C hang |
| **E05** | 5 | Keypad I2C empty | Keypad seat, **GP4 SDA**, **GP5 SCL** |
| **E06** | 6 | Keypad scan threw | GP4/GP5 |
| **E07** | 7 | VS1053 reset/DREQ dead | **XRESET GP26** (shield 9), **DREQ GP22** (shield 1) |

### E07 — read `DREQ during XRESET=a after=b` in `/hw_probe.txt`

| during | after | Likely cause |
|--------|-------|----------------|
| **0** | **1** | PASS (normal) |
| **1** | **1** | Reset did not drop DREQ — **XRESET** not reaching the chip, or **DREQ** not on GP22 (reads pull-up only) |
| **0** | **0** | DREQ stuck low — power/GND, or DREQ shorted |
| **1** | **0** | Chip never ready after reset — power sag or dead VS1053 |

Often appears with **E08/E09/E10** when the whole SPI bundle (SCK/MISO/GND) is loose; reseat **GND + SCK GP14** first, then XRESET/DREQ.
| **E08** | 8 | Chip selected, STATUS `0x0` (commands not in) | **SCK GP14** (shield 13) first, then **MOSI GP15** (shield 11) |
| **E09** | 9 | MISO never moves | **MISO GP16** (shield 12), **XCS GP20** (shield 7) |
| **E10** | 10 | STATUS `0xFFFF` / garbage | SCK GP14, MOSI GP15, MISO GP16, XCS GP20 |
| **E11** | 11 | Probe crashed (Python exception) | `/crash.txt` + `/hw_probe.txt` |

## Not fatal (WARN only)

These do **not** stop boot:

| Warn | Meaning |
|------|---------|
| `midi.TX/RX` on GP0/GP1 | Leftover UART aliases — OLED uses those pins |
| `led.PIN` on GP16 | Leftover — MISO is the real wire |
| Menu button idle `0` | Button held or shorted to GND |
| OLED ghost bus | Loose SDA/SCL/VCC but `0x3c` still seen |

## PASS

No red fatal. OLED + keypad buses answer, XRESET/DREQ work, VS1053 **STATUS version 4** (`0x40`–`0x4F`, usually `0x48`).
