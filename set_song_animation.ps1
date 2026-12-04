# Default is the quick rollback. -Enable removes recovery markers and re-enables.
param([switch]$Enable)
$ErrorActionPreference = "Stop"
$Port = if ($env:PICO_PORT) { $env:PICO_PORT } else { "COM3" }
if ($Enable) {
    $remoteCode = @'
import os
import config
assert getattr(config, 'SONG_PLAY_ANIMATION', False), 'SONG_PLAY_ANIMATION is False. Upload an enabled config before removing recovery markers.'
for name in ('/disable_song_animation', '/song_animation_pending'):
    try:
        os.remove(name)
    except OSError:
        pass
'@
} else {
    $remoteCode = @'
with open('/disable_song_animation', 'w') as marker:
    marker.write('Disabled by rollback command.\n')
'@
}
python -m mpremote connect $Port exec $remoteCode
if ($LASTEXITCODE -ne 0) { throw "Could not change animation setting on $Port" }
python -m mpremote connect $Port reset
if ($LASTEXITCODE -ne 0) { throw "Setting saved but Pico reset failed on $Port" }
if ($Enable) {
    Write-Host "Song animation enabled (if SONG_PLAY_ANIMATION is True). Pico restarting."
} else {
    Write-Host "Song animation disabled. Original static Song screen restored. Pico restarting."
}
