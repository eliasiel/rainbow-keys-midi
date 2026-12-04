# VS1053 Real-Time MIDI Plugin Loader
# Loads the official VS1053b RT-MIDI plugin for General MIDI synthesis

import time

# VS1053 RT-MIDI Plugin (official VS1053b plugin)
# This enables General MIDI synthesis on the VS1053
# Vendor data is a local deployment prerequisite; see docs/ASSETS.md.


# SCI Register addresses
REG_WRAM = 0x06
REG_WRAMADDR = 0x07
REG_AIADDR = 0x0A
REG_AUDATA = 0x05


def _deselect_sd(player):
    if hasattr(player, "_deselect_sd"):
        player._deselect_sd()


def load_rtmidi_plugin(player):
    """
    Load the RT-MIDI plugin into VS1053.
    
    Args:
        player: VS1053 instance with write_reg() method
    """
    from vs1053_patch import RTMIDI_PLUGIN
    print("Loading RT-MIDI plugin...")
    
    # Parse and load the plugin
    i = 0
    words_loaded = 0
    
    while i < len(RTMIDI_PLUGIN):
        # Get address (register number)
        addr = RTMIDI_PLUGIN[i]
        i += 1
        
        if i >= len(RTMIDI_PLUGIN):
            break
            
        # Get count
        n = RTMIDI_PLUGIN[i]
        i += 1
        
        if n & 0x8000:  # RLE (Run-Length Encoded) run
            n &= 0x7FFF  # Remove RLE flag
            if i >= len(RTMIDI_PLUGIN):
                break
            val = RTMIDI_PLUGIN[i]
            i += 1
            # Write the same value n times
            for _ in range(n):
                player.write_reg(addr, val)
                words_loaded += 1
        else:  # Copy run - write n different values
            for _ in range(n):
                if i >= len(RTMIDI_PLUGIN):
                    break
                val = RTMIDI_PLUGIN[i]
                i += 1
                player.write_reg(addr, val)
                words_loaded += 1
    
    print(f"  Loaded {words_loaded} words")
    
    # Activate the plugin
    print("  Activating MIDI mode...")
    player.write_reg(REG_AIADDR, 0x0050)  # Set application start address
    time.sleep_ms(100)
    
    # Send dummy data to kick-start the plugin
    # This is required to activate RT-MIDI mode
    player.wait_ready()
    _deselect_sd(player)
    player.xdcs.value(0)
    player.spi.write(bytes([0x00] * 32))  # Send 32 zero bytes
    player.xdcs.value(1)
    time.sleep_ms(200)
    
    # Check if MIDI mode is active
    # AUDATA register should read 0xAC45 when MIDI is active
    audata = player.read_reg(REG_AUDATA)
    print(f"  AUDATA: 0x{audata:04X}", end="")
    
    if audata == 0xAC45:
        print(" - MIDI Active! -")
    else:
        print(f" - Expected 0xAC45 (may still work)")
    
    # Set volume to maximum
    player.write_reg(0x0B, 0x0000)  # Volume register: 0x0000 = max volume
    
    print("RT-MIDI plugin loaded and activated!")


def note_on(player, channel, note, velocity):
    """Send MIDI Note On message"""
    player.wait_ready()
    _deselect_sd(player)
    player.xdcs.value(0)
    # VS1053 RT-MIDI requires each byte to be prefixed with 0x00
    player.spi.write(bytes([
        0x00, 0x90 | (channel & 0x0F),  # Note On + channel
        0x00, note & 0x7F,              # Note number
        0x00, velocity & 0x7F           # Velocity
    ]))
    player.xdcs.value(1)


def note_off(player, channel, note):
    """Send MIDI Note Off message"""
    player.wait_ready()
    _deselect_sd(player)
    player.xdcs.value(0)
    player.spi.write(bytes([
        0x00, 0x80 | (channel & 0x0F),  # Note Off + channel
        0x00, note & 0x7F,               # Note number
        0x00, 0x00                       # Velocity (0)
    ]))
    player.xdcs.value(1)


def program_change(player, channel, program):
    """Send MIDI Program Change (change instrument)"""
    player.wait_ready()
    _deselect_sd(player)
    player.xdcs.value(0)
    player.spi.write(bytes([
        0x00, 0xC0 | (channel & 0x0F),  # Program Change + channel
        0x00, program & 0x7F            # Program number
    ]))
    player.xdcs.value(1)


def set_channel_volume(player, channel, volume):
    """Set MIDI channel volume (CC 7)"""
    player.wait_ready()
    _deselect_sd(player)
    player.xdcs.value(0)
    player.spi.write(bytes([
        0x00, 0xB0 | (channel & 0x0F),  # Control Change + channel
        0x00, 0x07,                      # Volume control (CC 7)
        0x00, volume & 0x7F              # Volume value
    ]))
    player.xdcs.value(1)

