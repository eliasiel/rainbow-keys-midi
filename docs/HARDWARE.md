# Hardware and assembly notes

Components, interfaces, and assembly notes for the prototype. Detailed bench wiring is in [WIRING.md](WIRING.md); configuration in [src/config.py](../src/config.py) is the current software pin map.

## Bill of materials

- One Pimoroni Pico Plus 2 W (documented target).
- One Pimoroni RGB Keypad, 16 pads with APA102 LEDs and TCA9555 inputs.
- One HW-261 VS1053 shield, with its SD slot optional for the current flash-song configuration.
- One SSD1306 128×64 I2C OLED and four active-low menu buttons.
- One PAM8403 amplifier and suitable speakers; exact speaker impedance/rating is unverified.
- USB/5 V supply or power bank, interconnects, and common ground distribution. Required current rating is unverified.
- Printed enclosure, shelves, M3 screws, and heat-set inserts. Typical insert count is 16, or 20 with the optional Pico lid mounting arrangement; verify actual build configuration.

## Interfaces

OLED SCL/SDA use GP0/GP1, with buttons on GP6/GP2/GP8/GP9. Keypad SDA/SCL use GP4/GP5; LED CS/clock/data use GP17/GP18/GP19. VS1053 clock/MOSI/MISO use GP14/GP15/GP16, XCS GP20, XDCS GP21, DREQ GP22, and reset GP26. Shield SD CS uses GP13 on the shared SPI bus.

The documented harness uses 5 V for the codec shield/amplifier supply and 3.3 V for the OLED, with a common ground. Confirm each actual module's voltage compatibility, amplifier wiring, supply current budget, and power-bank behavior before assembly. These ratings have not been measured. Do not infer voltage tolerance from the signal names.

## Assembly sequence

1. Confirm board/module revisions and compare the GPIO labels with the wiring document; GPIO numbers are not physical header positions.
2. With power disconnected, assemble ground and supply distribution, then keypad, OLED/buttons, and codec signal wiring.
3. Inspect for shorts, reversed supply connections, and conflicting chip-selects. Verify the actual supply/module specifications before applying power.
4. Bring up one subsystem at a time using the documented hardware checks. Establish audio operation before optional SD integration.
5. Resolve deployment prerequisites and install the matching firmware/files. Validate modes, mute/unmute, restart, and sustained playback on the assembled unit.
6. Generate and inspect the enclosure before printing. Dry-fit components and fasteners before installing heat-set inserts or closing the case.

## Mechanical design

`enclosure/encloser.py` generates the Blender model; `enclosure/export_print.py` joins print assemblies and exports STL parts. `enclosure/m3_hardware.py` centralizes nominal 4.1 mm insert bores, 5.5 mm blind depth, and 3.4 mm screw clearance. These are design values; printer tolerances and supplier insert dimensions must be verified. See [enclosure documentation](../enclosure/README.md).

## Firmware constraints

The main loop polls keypad/menu inputs and dispatches modes. SongEngine uses packed event data and a boot-allocated buffer to reduce heap fragmentation. OLED and SD activity can disrupt MIDI on the shared software buses; timing and bus ownership are central design constraints. Host simulations cannot establish real GPIO timing, audio quality, electrical safety, or print fit.
