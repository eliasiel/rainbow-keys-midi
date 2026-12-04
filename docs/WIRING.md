# Wiring — Kid MIDI Toy (Pico + VS1053 + OLED + Keypad)

Canonical pin numbers live in `[src/config.py](../src/config.py)`. This doc explains **how to wire** and **how to debug** connections.

Hardware: **Pimoroni Pico Plus 2 W**, **HW-261 VS1053 shield**, **SSD1306 OLED (128×64 I2C)**, **Pimoroni RGB Keypad**, **PAM8403 amp**.

---

## GPIO vs header pin (common mistake)

On the Pico, **GP number ≠ silkscreen “pin 10/11”** on the header.


| GPIO | Header pin (count from USB) |
| ---- | --------------------------- |
| GP0  | 1                           |
| GP1  | 2                           |
| GP2  | 4                           |
| GP6  | 9                           |
| GP10 | 14                          |
| GP11 | 15                          |
| GP13 | 17                          |
| GP14 | 19                          |
| …    | …                           |


Always wire by **GP** labels on the Pico pinout diagram, not by counting “pin 10” on the board edge.

---

## OLED (SSD1306 I2C + 4 menu buttons)

**Permanent dupont colors** (display + menu). **VCC / GND** stay **red / black** with the rest of the harness.

### I2C — confirmed wiring


| OLED module | Pico    | Header pin      | Wire color |
| ----------- | ------- | --------------- | ---------- |
| **SCL**     | **GP0** | 1               | **Purple** |
| **SDA**     | **GP1** | 2               | **Orange** |
| **VCC**     | **3V3** | 36              | **Red**    |
| **GND**     | **GND** | 38 (or any GND) | **Black**  |


- Match **printed labels** on the OLED (`SDA`, `SCL`) — module pin order is often `GND VCC SCL SDA`, not left-to-right.
- **Do not swap SDA and SCL** unless a scan test proves they are reversed.
- Use **short** duponts; route **away** from VS1053 SPI jumpers (GP14–16).
- **3V3 only** — do not use 5 V on a 3.3 V SSD1306.
- Firm **VCC + GND** first; loose power blanks the panel instantly.

SoftI2C runs at **50 kHz** in config (stable on dupont wires).

### Menu buttons (active LOW → GND)


| Button    | GPIO | Header pin | UI   | Wire color |
| --------- | ---- | ---------- | ---- | ---------- |
| K1 / UP   | GP6  | 9          | UP   | **Yellow** |
| K2 / DOWN | GP2  | 4          | DOWN | **Brown** |
| K3 / #    | GP8  | 11         | #    | **White**  |
| K4 / *    | GP9  | 12         | *    | **Blue**   |

Fixed OLED dupont colors by GPIO: **GP0 purple**, **GP1 orange**, **GP2 brown**, **GP6 yellow**, **GP8 white**, **GP9 blue**.


Each button: one leg to GPIO, other leg to **GND**. Internal pull-ups are enabled in firmware.

**Do not use GP4/GP5** for OLED or buttons — those are the **keypad I2C** bus.

---

## VS1053 + SD card (shared SPI)

**Permanent dupont colors** (your bench harness — see photos in repo history). **5V / GND** stay **red / black** on the Wago blocks (not counted below).

| Shield signal      | Pico GPIO                              | Wire color |
| ------------------ | -------------------------------------- | ---------- |
| SCK (pin 13)       | **GP14**                               | **Brown**  |
| MOSI (pin 11)      | **GP15**                               | **White**  |
| MISO (pin 12)      | **GP16**                               | **Yellow** |
| X-CS (pin 7)       | **GP20**                               | **Blue**   |
| X_DCS (pin 8)      | **GP21**                               | **Orange** |
| DREQ (pin 1)       | **GP22**                               | **Purple** |
| X_RESET (pin 9)    | **GP26**                               | **Green**  |
| **SD CS (pin 10)** | **GP13** (extra wire — easy to forget) | *(separate dupont — not in the GP14–26 color set)* |

Fixed VS1053 dupont colors by GPIO: **GP14 brown**, **GP15 white**, **GP16 yellow**, **GP20 blue**, **GP21 orange**, **GP22 purple**, **GP26 green** (plus **red/black** for 5V/GND).

SD and VS1053 **share** SCK/MOSI/MISO. SD access pauses OLED I2C in software to reduce glitches.

---

## Standalone SD module (isolated test)

Use this when you want to test a **separate** microSD breakout **without** the VS1053 shield on the SPI bus.

**Before wiring:** unplug VS1053 jumpers on **GP13–16** (and ideally the whole shield SPI/CS bundle) so nothing else drives SCK/MOSI/MISO.


| SD module label | Pico GPIO | Header pin      |
| --------------- | --------- | --------------- |
| **GND**         | **GND**   | 38 (or any GND) |
| **VCC**         | **3V3**   | 36              |
| **CS**          | **GP7**   | 10              |
| **MOSI / DI**   | **GP11**  | 15              |
| **MISO / DO**   | **GP12**  | 16              |
| **SCK / CLK**   | **GP10**  | 14              |


- **Do not swap MOSI and MISO** — DI goes to GP11, DO goes to GP12.
- Card must be **FAT32**.
- These pins stay free in the full toy build (OLED/keypad/audio use other GPIOs).

Run (REPL closed on COM3):

```powershell
python -m mpremote connect COM3 run src/sd_module_alone_test.py
```

**PASS** prints the card root (and `/sd/songs` if present). **FAIL** usually means wrong DO pin, swapped MOSI/MISO, missing CS on GP7, or VS1053 still wired to GP10–16.

This test does **not** change `config.py`. Production still uses the shield SD on **GP13 + GP14–16**.

---

## Pimoroni RGB Keypad


| Function | GPIO                                         |
| -------- | -------------------------------------------- |
| I2C SDA  | GP4                                          |
| I2C SCL  | GP5                                          |
| INT      | GP3                                          |
| LED data | GP17–19 (SPI — built into Pimoroni firmware) |


Keypad uses **hardware I2C0**; OLED uses **SoftI2C on GP0/GP1** so the two buses do not clash.

---

## Power & ground

- **5V harness:** **red** only (Pico VBUS, VS1053 5V, amp +5V).
- **GND harness:** **black** only (Pico, VS1053, amp, OLED, buttons).
- **Common GND** between Pico, VS1053 shield, amp, and OLED.
- Amp **GND** must go to the same ground rail as the Pico — a wrong Wago pin has caused SD and audio failures before.
- OLED **VCC** direct to Pico **3V3** header is more reliable than a flaky breadboard rail.

---

## Pin map (quick reference)


| GPIO    | Function                                       |
| ------- | ---------------------------------------------- |
| GP0     | OLED SCL (SoftI2C)                             |
| GP1     | OLED SDA (SoftI2C)                             |
| GP2     | OLED button DOWN                               |
| GP3     | Keypad INT                                     |
| GP4–5   | Keypad I2C                                     |
| GP6     | OLED button UP                                 |
| GP7     | Standalone SD CS (test module only)            |
| GP8     | OLED button #                                  |
| GP9     | OLED button *                                  |
| GP10–12 | Standalone SD SCK/MOSI/MISO (test module only) |
| GP13    | Shield SD chip select                          |
| GP14–16 | SPI (VS1053 + SD)                              |
| GP17–19 | Keypad LEDs                                    |
| GP20–21 | VS1053 CS                                      |
| GP22    | VS1053 DREQ                                    |
| GP26    | VS1053 reset                                   |


---

## Test scripts (run with REPL closed on COM3)

```powershell
# Scan I2C — want ['0x3c'] only, not GHOST or empty
python -m mpremote connect COM3 run src/oled_wiring_test.py

# Find which GPIO pair the OLED is actually on
python -m mpremote connect COM3 run src/oled_find.py

# Menu loop — no SPI/SD/audio (wiring vs logic)
python -m mpremote connect COM3 run src/oled_menu_test.py

# OLED buttons
python -m mpremote connect COM3 run src/button_test.py
```

### How to read results


| Symptom                                          | Likely cause                                                 |
| ------------------------------------------------ | ------------------------------------------------------------ |
| Scan `['0x3c']` only                             | I2C wiring OK                                                |
| Scan **empty** on GP0/GP1                        | SDA/SCL/VCC not on those pins or not connected               |
| Scan **GHOST** (dozens of addresses)             | Floating SDA/SCL, loose dupont, or bad VCC                   |
| Blank **when you touch** a wire                  | Replace that dupont; reseat VCC/GND                          |
| `oled_menu_test` stable, toy blanks on song load | SPI/SD conflict (software mitigates; fix cables still helps) |


---

## Troubleshooting checklist

1. **Four OLED wires** — SCL (GP0), SDA (GP1), VCC, GND — new duponts, both ends seated.
2. **No stray wires** on GP10/GP11 from old experiments.
3. **SD CS** — shield pin 10 → GP13.
4. **One serial owner** — close Cursor REPL / Thonny before `upload_to_pico.ps1` or mpremote.
5. After rewiring, update `src/config.py` `OLEDConfig.SDA` / `SCL` if pins change, then `.\upload_to_pico.ps1`.

More history and verified tests: `WORKING_SETUP_LOG.md` (local-only, excluded from Git).