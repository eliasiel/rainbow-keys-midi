# Shared SPI: VS1053 + shield SD — agent handoff

The external HW-125 SD module is **abandoned**. Production SD is the **slot on the HW-261 VS1053 shield**, on the **same SoftSPI bus** as the codec. This file is the contract for the next agent: wiring, current code, what already broke, how to test, what “done” means.

Do **not** reintroduce a standalone SD module. Do **not** use hardware `SPI(1)` on GP10/11/12 for this path (those pins are not the shield bus).

---

## Goal

The toy (Pico Plus 2 W / RP2350, COM3) must:

1. Mount FAT32 `/sd` from the **shield** slot.
2. List and load `/sd/songs/*.sev` in Songs mode.
3. Play RT-MIDI on the VS1053 after every SD access.
4. Survive **repeated** SD ↔ audio handoffs (enter/exit Songs, play a song, go back to piano) without “songs 0”, dead audio, or a USB dropout.

The bus is **one SoftSPI** + **two chip-selects**. Only one device may drive MISO at a time. The HW-261 **does not tristate** the VS1053 reliably, so we **hold XRESET low** while the SD card owns the bus.

---

## Hardware (required)

Unplug the HW-125 completely (CS/SCK/MOSI/MISO/VCC/GND). Put the FAT32 card in the **shield** slot.

| Shield | Pico | Notes |
|--------|------|--------|
| SCK pin 13 | **GP14** | Shared clock |
| MOSI pin 11 | **GP15** | Shared MOSI |
| MISO pin 12 | **GP16** | Shared MISO |
| X-CS pin 7 | **GP20** | VS1053 command CS |
| X_DCS pin 8 | **GP21** | VS1053 data CS |
| DREQ pin 1 | **GP22** | |
| X_RESET pin 9 | **GP26** | **Park = drive 0** during SD |
| **SD CS pin 10** | **GP13** | Easy to forget. Idle **high**. |
| 5V / GND | VBUS + common GND | Amp +5V on VBUS; OLED on 3V3 only |

Leave OLED (GP0/1), buttons (K1=GP6 UP, K2=GP2 DOWN, K3=GP8 #, K4=GP9 *), and the Pimoroni RGB keypad (GP3, GP4/5, GP17–19) as they are. **GP13 is SD CS only** — if it sits low, VS1053 STATUS reads `0x0000` instead of version 4.

Card: FAT32, folder `/songs/`, `.sev` files. Same card that listed 8 songs on the discarded module.

---

## Config flags (`src/config.py`)

```
SD_SHARED_BUS = True
SD.CS / SCK / MOSI / MISO = 13 / 14 / 15 / 16
SD.SPI_ID = None          # SoftSPI only on this bus
SD.BAUDRATE = 100_000     # after init; sd_card.py inits at 40 kHz
SD_MOUNT_ONCE = True      # keep VFS mounted; hand off SPI, do not umount every time
SD_MOUNT_AT_BOOT = True
DEBUG = False             # True = STATUS / SONGDBG spam
```

If `SD_SHARED_BUS` is False, mount uses a **dedicated** SoftSPI (old HW-125 path). That path is dead. Do not flip it back unless the user asks.

---

## Ownership model (already in code)

`sd_reader._owner` is `"none" | "sd" | "audio"`.

```
boot
  init_player()           # VS1053 SoftSPI @ 1 MHz, sd_cs high
  prepare_sd_bus(player)  # XCS/XDCS high, XRESET=0, SPI @ 100 kHz, dummy 0xFF
  mount(shared_spi, sd_cs)
  recover_midi_after_sd(hard=True) / prime_audio()
      handoff_to_audio()  # SD CS high, XRESET=1, SPI @ 1 MHz
      reload RT-MIDI

Songs / any /sd read
  acquire_sd(player)
      ensure_mounted()    # park codec, owner=sd, verify listdir /sd
      *** read files NOW — do not prime_audio yet ***
  then prime_audio(hard=True)   # bus back to codec

VS1053.midi_* / read_reg
  _prepare_bus()          # raises if owner=="sd"  →  “call prime_audio first”
```

### Critical rule (this bit the user)

`refresh_sd()` used to **prime audio before** listing `.sev` files. After `prime_audio`, owner is `"audio"`. The next `/sd` read is garbage or `OSError`, Songs shows **0 songs**, then a remount fight. **Any `/sd` I/O must happen while owner is `"sd"`.** Prime only after the last byte is read.

`SDCard.before_transaction` (`_prepare_sd_transaction`) refuses block I/O unless `_owner == "sd"`.

---

## Files that own this problem

| File | Role |
|------|------|
| `src/config.py` | Pins + `SD_SHARED_BUS` |
| `src/sd_reader.py` | Mount, park/wake, `acquire_for_read`, `handoff_to_audio`, owner |
| `src/sd_card.py` | SPI SD protocol; 40 kHz init; CMD16 skipped on SDHC |
| `src/toy_audio.py` | `init_player`, `prepare_sd_bus`, `prime_audio`, `recover_midi_after_sd`, `rebind_spi` |
| `src/midi_keypad_demo.py` | `VS1053` class; `_prepare_bus` owner guard; RT-MIDI plugin |
| `src/kid_midi_toy.py` | `acquire_sd` / `refresh_sd` / boot mount / Songs mode |
| `src/song_engine.py` | `.sev` load (needs a live `/sd` while owner=sd) |
| `src/sd_mount_test.py` | Isolated mount + list |
| `src/sd_shield_cmd0.py` | Raw CMD0 on shield (`0x01` = card alive, `0xFF` = silent) |
| `src/sd_audio_stress_test.py` | 12× full `.sev` read + RT-MIDI |
| `src/song_list_probe.py` | Reproduces Songs-mode load path |
| `hw_tests/run.py` | `sd`, `sd-audio-stress`, `audio` |

Upload after edits:

```
.\upload_to_pico.ps1 src\config.py
.\upload_to_pico.ps1 src\sd_reader.py
# or full: .\upload_to_pico.ps1
```

Pico is **COM3**. Close Cursor/Thonny REPL first. USB dropouts are common; unplug/replug if `mpremote` cannot open the port.

---

## How to test (in order)

Close REPL. Card **in the shield**. Pin 10 → GP13 on.

```powershell
python -m mpremote connect COM3 run src/vs1053_pin_idle.py
# GP13 must not sit low

python -m mpremote connect COM3 run src/vs1053_audio_test.py
# STATUS version 4, AUDATA ~0xAC45, three notes

python -m mpremote connect COM3 run src/sd_shield_cmd0.py
# want 0x01 in the reply bytes; all 0xFF = card/CS/power

python -m mpremote connect COM3 run src/sd_mount_test.py
# shared= True, pins CS=GP13 SCK=GP14 MOSI=GP15 MISO=GP16
# mount: True, /sd/songs and .sev count

python -m mpremote connect COM3 run src/song_list_probe.py
# VS1053 up → park → list_songs → prime

python hw_tests/run.py sd-audio-stress
# 12/12 PASS is the bar we already hit once on this bus
```

Then boot the toy (`main.py` / `kid_midi_toy.py`): Songs mode must show the song list **after** piano/MIDI has run.

---

## Known failure modes (do not “fix” by guessing pins)

| Symptom | Likely cause |
|---------|----------------|
| VS1053 STATUS `0x0000` | SD CS (GP13) held low; card sitting on MISO. Unplug pin 10 or idle CS high. |
| CMD0 all `0xFF` | Card unseated, pin 10 off GP13, 5V sag (amp), or codec still driving MISO (XRESET not 0). |
| Boot `SD ok`, Songs `0` / no `/sd/songs` | `prime_audio` ran **before** `list_songs` / `load_sev`. Owner flipped too early. |
| After leaving Songs, MIDI dead or recurring SD error | Missing `prime_audio(hard=True)` or RT-MIDI not reloaded after park. |
| `VS1053 SPI used while SD owns bus` | MIDI called during an SD read. Finish the read, then hand off. |
| `SD SPI used while owner=audio` | VFS read after handoff. Call `acquire_sd` / `ensure_mounted` first. |
| USB vanish / COM3 gone | 5V sag (PAM8403). Unplug amp 5V while debugging SD. |
| SoftI2C OLED blanks during SD | Expected-ish; `OLED_SPI_SETTLE_MS` exists. Do not move OLED onto GP4/5. |

---

## What was already hardened (keep it)

- Park VS1053 (`XRESET=0`, XCS/XDCS=1) for every SD init/read on the shared bus.
- One SoftSPI object shared: `player.spi` + `player.sd_cs` passed into `sd_reader.mount(...)`.
- `SD_MOUNT_ONCE`: do not umount after every song list if verify still works; remount only when `/sd` is stale.
- After SD: `handoff_to_audio` → SPI 1 MHz → release reset → `load_rtmidi` when the codec was parked.
- `sd_card.py`: init at **40 kHz** (CMD8 was unreliable at 100 kHz on SoftSPI); SDHC may skip failed CMD16.
- Stress test **12/12** passed once after the owner/handoff rewrite. Songs mode still failed later in real use (prime-before-read, remount after play). That UX path is the remaining bug, not “no card.”

---

## What to implement / finish

1. **Single acquire API.** Songs browse, song load, and boot must all: park → verify `/sd` → **read everything needed into RAM** → `prime_audio(hard=True)`. Never list or `load_sev` after prime.
2. **Do not remount if verify works.** Extra CMD0/init is what flakes the card. Prefer `listdir("/sd")` as liveness.
3. **Keep MIDI off during the SD window.** No pad notes, no OLED SoftI2C if it stalls SoftSPI (Songs already freezes OLED while playing).
4. **If CMD0 is `0xFF` on the shield**, it is hardware (card click, pin 10, 5V sag) — say so; do not retune baud in a loop.
5. **Success:** `sd-audio-stress` 12/12; toy boot `SD ok`; enter Songs twice after playing piano and see a non-empty list; exit Songs and piano still sounds; no COM3 dropout.

---

## HW-125 (do not revive unless asked)

Module was flaky: AMS1117 did not regulate (tab 4.82 V on 5 V in). 3.3 V VCC got CMD0/`0x01` and **one** successful mount (8 `.sev`). Hardware SPI1 on GP10/11/12 was silent. SoftSPI 1/2. Abandoned. Config comments may still mention it; ignore them for this task.

---

## Pico commands

```powershell
python -m mpremote connect COM3 fs ls
.\upload_to_pico.ps1 src\FILE.py
python -m mpremote connect COM3 run src/sd_mount_test.py
```

If COM3 is busy: close REPL, wait, or unplug USB. Port list: only `COM3 USB Serial Device` is the Pico.
