# Third-party notices

The root [MIT License](../LICENSE) covers original software. The following derived drivers retain their upstream terms.

## MicroPython

`src/ssd1306.py` and `src/sd_card.py` derive from MicroPython drivers. See [MicroPython license](../LICENSES/MicroPython.txt). Local modifications include I2C retries, display guarding, and SD bus handling. These files are not unmodified upstream releases.

References: [MicroPython](https://github.com/micropython/micropython), [SD card driver](https://github.com/micropython/micropython-lib/tree/master/micropython/drivers/storage/sdcard).

## Pimoroni

`src/picokeypad.py` is a Python port of Pimoroni's RGB keypad implementation. See [Pimoroni license](../LICENSES/Pimoroni.txt), Copyright 2021 Pimoroni Ltd, and the [upstream project](https://github.com/pimoroni/pimoroni-pico).

## VS1053 MIDI patch

The MIDI start patch is not bundled. Provide `src/vs1053_patch.py` locally under the vendor's applicable terms. See the [vendor documentation](https://www.vlsi.fi/fileadmin/software/VS10XX/rtmidi.pdf) and [asset prerequisites](ASSETS.md). The project license does not grant rights to redistribute vendor firmware.

## Dependencies and media

Python packages are installed from the dependency manifests rather than vendored. Their licenses remain with their respective distributions. Optional model weights may have separate access and usage terms. External music, graphics, models, and firmware binaries are not included; no ownership of third-party marks shown on the prototype is claimed.
