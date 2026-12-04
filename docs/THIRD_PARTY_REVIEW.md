# Third-party and provenance review

## Original work

The owner approved publication of original source and MIT licensing on 2026-12-04. `LICENSE` applies to owner-authored software. This approval does not relicense external music, images, model weights, or vendor firmware.

## Bundled drivers

- `src/ssd1306.py` and `src/sd_card.py` derive from MicroPython drivers. Retained the upstream MIT notice in `LICENSES/MicroPython.txt`, retrieved from https://raw.githubusercontent.com/micropython/micropython/v1.18/LICENSE. These are locally modified copies, not claimed to be byte-identical to that release. Local changes include I2C retries/display guarding and SD bus behavior. The SD interface/documentation was checked against https://raw.githubusercontent.com/micropython/micropython-lib/master/micropython/drivers/storage/sdcard/sdcard.py.
- `src/picokeypad.py` identifies a Python port of Pimoroni's keypad implementation. Retained the MIT notice, Copyright 2021 Pimoroni Ltd, in `LICENSES/Pimoroni.txt`, retrieved from https://raw.githubusercontent.com/pimoroni/pimoroni-pico/main/LICENSE. The port is locally modified; no exact original source commit is asserted.

## Excluded vendor data

The VS1053b MIDI start patch was duplicated in `rtmidi_plugin.py` and `midi_keypad_demo.py`. Both arrays were verified equal before extraction into ignored `src/vs1053_patch.py`. Loaders retain their behavior using that local module. The full upload manifest includes the prerequisite and will fail preflight when absent. No vendor words remain in the publication candidate Python files.

Vendor documentation: https://www.vlsi.fi/fileadmin/software/VS10XX/rtmidi.pdf. Redistribution terms for the start patch were not established; the vendor archive fetch failed certificate validation. TLS verification was not disabled. Exclusion resolves redistribution for this source publication; it does not establish permission for future bundling. Obtain the payload and applicable terms directly from the vendor for local use.

## Dependencies and external assets

Requirements files name packages to install; virtual environments, wheels, model weights, archived SDKs, music, graphics files, and firmware binaries are not distributed. Existing license notices remain with installed packages. No incompatible bundled dependency was identified in the reviewed source set. This is not a comprehensive legal opinion or a certification of every optional model/service term.

External assets remain ignored at the owner's request. Original embedded icon code is included under the owner's source approval. If any such code was actually derived from externally licensed artwork, disclose that origin and obtain permission or exclude it before publication. No blanket claim of ownership is made over downloaded media.
