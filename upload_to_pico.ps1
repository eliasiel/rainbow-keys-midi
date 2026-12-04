# Upload the Kid MIDI toy to the Pico via mpremote.
# After a nuke/reflash, run: .\upload_to_pico.ps1
# Upload one file:     .\upload_to_pico.ps1 sd_module_alone_test.py
#                       .\upload_to_pico.ps1 src\config.py
# Boot intro only (leaves songs and SD alone): .\upload_to_pico.ps1 -IntroOnly
# No serial monitor needed - full upload reboots into main.py when done.
#
# Audio / SPI safety:
# - Close Thonny, MicroPico REPL, and other COM owners before upload.
# - Do not run mpremote exec while main.py is playing (re-inits VS1053 on a busy bus).
# - If upload aborts halfway, rerun the full script (not a lone cp).
# - If sound dies after dev work: unplug USB ~5s, replug; or .\upload_to_pico.ps1 then wait for intro.

param(
    [Parameter(Position = 0)]
    [string]$File,
    [switch]$IntroOnly,
    [switch]$NoReset
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Src = Join-Path $Root "src"
$Port = if ($env:PICO_PORT) { $env:PICO_PORT } else { "COM3" }
if ($File -and $IntroOnly) {
    throw "Choose a single file or -IntroOnly, not both."
}
$IntroAssets = Join-Path $Root "assets\intro"
$IntroFiles = @("toy_const.py", "toy_maker.py", "song_engine.py", "toy_anims.py", "toy_startup.py", "toy_ui.py", "kid_midi_toy.py")

# Exactly what kid_midi_toy needs (import tree), plus main.py to auto-boot.
# Order: dependencies first, then the app, then main.py last.
$Files = @(
    "config.py",
    "picokeypad.py",
    "ssd1306.py",
    "display.py",
    "sd_card.py",
    "sd_reader.py",
    "sd_mount_test.py",
    "sd_module_alone_test.py",
    "sd_module_ruleout.py",
    "sd_cs_wide_scan.py",
    "sd_legacy_scan.py",
    "rtmidi_plugin.py",
    "vs1053_patch.py",
    "midi_keypad_demo.py",
    "midi_parser.py",
    "icons.py",
    "loading.py",
    "song_engine.py",
    "song_mode.py",
    "toy_const.py",
    "toy_audio.py",
    "toy_chords.py",
    "toy_loop.py",
    "toy_simon.py",
    "toy_maker.py",
    "toy_band.py",
    "toy_anims.py",
    "toy_startup.py",
    "oled_watch.py",
    "toy_log.py",
    "log_dump.py",
    "hw_startup_test.py",
    "vs1053_jumper_test.py",
    "toy_ui.py",
    "toy_volume.py",
    "toy_song_art.py",
    "kid_midi_toy.py",
    "main.py",
    "button_test.py",
    "oled_wiring_test.py",
    "oled_find.py",
    "oled_menu_test.py"
)

function Test-PicoPort {
    param([string]$ComPort)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    python -m mpremote connect $ComPort fs ls 2>&1 | Out-Null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prev
    return $ok
}

function Resolve-UploadTarget {
    param([string]$Name)

    $candidates = @(
        $Name,
        (Join-Path $Root $Name),
        (Join-Path $Src $Name),
        (Join-Path $Src ($Name -replace '^src[/\\]', ''))
    )

    foreach ($candidate in $candidates) {
        if (-not $candidate) { continue }
        if (Test-Path $candidate -PathType Leaf) {
            $local = (Resolve-Path $candidate).Path
            $rel = $local.Substring($Root.Length).TrimStart('\', '/')
            if ($rel -like "src\*" -or $rel -like "src/*") {
                $remote = ($rel -replace '^src[/\\]', '') -replace '\\', '/'
            } else {
                $remote = ($rel -replace '\\', '/')
            }
            return @{ Local = $local; Remote = $remote }
        }
    }

    Write-Error "File not found: $Name (tried name, src\$Name, and project-relative paths)"
}

function Upload-PicoFile {
    param(
        [string]$LocalPath,
        [string]$RemotePath
    )
    Write-Host "  $RemotePath"
    python -m mpremote connect $Port cp $LocalPath ":$RemotePath"
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed uploading $RemotePath"
        exit 1
    }
}

function Upload-IntroAssets {
    # Only these two supplied files belong on flash. No MIDI/MP3/GIF/generator.
    Upload-PicoFile -LocalPath (Join-Path $IntroAssets "startup_rgb.py") -RemotePath "startup_rgb.py"
    Upload-PicoFile -LocalPath (Join-Path $IntroAssets "rainbow_keys_intro.sev") -RemotePath "rainbow_keys_intro.sev"

    $probe = @'
import os
try:
 os.stat('/rainbow_keys_intro.olbm')
 print('PRESENT')
except OSError:
 print('MISSING')
'@
    $state = @(python -m mpremote connect $Port exec $probe)
    if ($LASTEXITCODE -ne 0) {
        throw "Cannot check the existing OLED intro on the Pico."
    }
    if ($state -contains "PRESENT") {
        Write-Host "  Keeping existing /rainbow_keys_intro.olbm"
    } elseif ($state -contains "MISSING") {
        $localOlbm = Join-Path $IntroAssets "rainbow_keys_intro.olbm"
        if (Test-Path $localOlbm -PathType Leaf) {
            Upload-PicoFile -LocalPath $localOlbm -RemotePath "rainbow_keys_intro.olbm"
        } else {
            Write-Warning "rainbow_keys_intro.olbm is missing locally and on the Pico. The firmware will use the previous boot intro until it is supplied in assets\intro."
        }
    } else {
        throw "Unexpected OLED intro probe response: $state"
    }
}

function Restart-Pico {
    Write-Host ""
    Write-Host "Upload complete. Rebooting into the toy..."
    python -m mpremote connect $Port reset
    if ($LASTEXITCODE -ne 0) {
        throw "Upload finished but the Pico reset FAILED (exit $LASTEXITCODE). Press reset or replug USB."
    }
    Write-Host "Done. Toy restarted."
}

Write-Host "Pico upload -> $Port"
Write-Host "Close any open REPL on $Port only if upload fails."
Write-Host ""

# Local Band Builder arrangements: map source names to the runtime /band_songs catalog.
# Contract checked by tools/test_deployment_manifest.py; media stays ignored.
$BandSongs = @(
    @{ Local = "rock_builder.sev"; Remote = "Rock Builder.sev" },
    @{ Local = "funk_factory.sev"; Remote = "Funk Factory.sev" },
    @{ Local = "space_quest.sev"; Remote = "Space Quest.sev" },
    @{ Local = "jungle_parade.sev"; Remote = "Jungle Parade.sev" },
    @{ Local = "pirate_adventure.sev"; Remote = "Pirate Adventure.sev" },
    @{ Local = "sunny_reggae.sev"; Remote = "Sunny Reggae.sev" }
)
$SongsAssets = Join-Path $Root "assets\Rainbow Band\songs"

# Preflight: refuse to start a full upload if anything required is missing or
# obviously broken, so the Pico is never left with a half-updated set.
if (-not $File) {
    $problems = @()
    $requiredFiles = if ($IntroOnly) { $IntroFiles } else { $Files }
    foreach ($f in $requiredFiles) {
        if (-not (Test-Path (Join-Path $Src $f) -PathType Leaf)) {
            $problems += "missing source file: src\$f"
        }
    }
    foreach ($s in $(if ($IntroOnly) { @() } else { $BandSongs })) {
        $p = Join-Path $SongsAssets $s.Local
        if (-not (Test-Path $p -PathType Leaf)) {
            $problems += "missing local band song: $($s.Local) (see docs/ASSETS.md)"
        } else {
            $bytes = [System.IO.File]::ReadAllBytes($p)
            if ($bytes.Length -lt 64 -or [System.Text.Encoding]::ASCII.GetString($bytes, 0, 4) -ne "SEVT") {
                $problems += "bad .sev (size/magic): $($s.Local)"
            }
        }
    }
    foreach ($name in @("startup_rgb.py", "rainbow_keys_intro.sev")) {
        if (-not (Test-Path (Join-Path $IntroAssets $name) -PathType Leaf)) {
            $problems += "missing boot asset: assets\intro\$name"
        }
    }
    $introSev = Join-Path $IntroAssets "rainbow_keys_intro.sev"
    if (Test-Path $introSev -PathType Leaf) {
        $bytes = [System.IO.File]::ReadAllBytes($introSev)
        if ($bytes.Length -lt 58 -or [System.Text.Encoding]::ASCII.GetString($bytes, 0, 4) -ne "SEVT" -or
            [BitConverter]::ToUInt16($bytes, 4) -ne 3 -or [BitConverter]::ToUInt16($bytes, 6) -ne 4 -or
            [BitConverter]::ToUInt32($bytes, 8) -ne 5220 -or [BitConverter]::ToUInt32($bytes, 12) -lt 1 -or
            $bytes.Length -ne (58 + 9 * [BitConverter]::ToUInt32($bytes, 12))) {
            $problems += "invalid boot SEV: expected v3, 4 parts, 5220 ms and a complete event payload"
        }
    }
    if ($problems.Count -gt 0) {
        Write-Host "Preflight FAILED - nothing was uploaded:" -ForegroundColor Red
        $problems | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
        exit 1
    }
    Write-Host "Preflight OK ($($requiredFiles.Count) source files and required assets)."
    Write-Host ""
}

$ready = $false
for ($i = 1; $i -le 20; $i++) {
    if (Test-PicoPort -ComPort $Port) {
        $ready = $true
        break
    }
    if ($i -eq 1) {
        Write-Host "Waiting for $Port (attempt $i/20)..."
    } elseif ($i % 5 -eq 0) {
        Write-Host "Still waiting... ($i/20) Close the Pico REPL in Cursor/Thonny."
    }
    Start-Sleep -Seconds 2
}

if (-not $ready) {
    Write-Error "Cannot access $Port. Close MicroPico REPL or Thonny, then rerun .\upload_to_pico.ps1"
    exit 1
}

if ($File) {
    $target = Resolve-UploadTarget -Name $File
    Write-Host "Uploading 1 file..."
    if ($target.Remote -like "anims/*") {
        python -m mpremote connect $Port exec "try:`n import os`n os.mkdir('anims')`nexcept Exception:`n pass"
    }
    Upload-PicoFile -LocalPath $target.Local -RemotePath $target.Remote
    Write-Host ""
    if ($NoReset) {
        Write-Host "Done. Uploaded $($target.Remote) - use -NoReset only for tests; reset manually before play."
    } else {
        Restart-Pico
    }
    exit 0
}

if ($IntroOnly) {
    Write-Host "Uploading intro code and assets only..."
    foreach ($f in $IntroFiles) {
        Upload-PicoFile -LocalPath (Join-Path $Src $f) -RemotePath $f
    }
    Upload-IntroAssets
    Restart-Pico
    exit 0
}

Write-Host "Uploading $($Files.Count) files..."
foreach ($f in $Files) {
    $path = Join-Path $Src $f
    Upload-PicoFile -LocalPath $path -RemotePath $f
}
Upload-IntroAssets

Write-Host ""
Write-Host "Uploading Band Builder songs to :band_songs/ ..."
python -m mpremote connect $Port exec "try:`n import os`n os.mkdir('band_songs')`nexcept Exception:`n pass"
if ($LASTEXITCODE -ne 0) { throw "Could not prepare band_songs on device." }
foreach ($s in $BandSongs) {
    Upload-PicoFile -LocalPath (Join-Path $SongsAssets $s.Local) -RemotePath "band_songs/$($s.Remote)"
}

# OLED animation packs (anims/ on Pico). Large binaries via mpremote cp.
$AnimsDir = Join-Path $Src "anims"
if (Test-Path $AnimsDir) {
    Write-Host ""
    Write-Host "Uploading anims/ ..."
    python -m mpremote connect $Port exec "try:`n import os`n os.mkdir('anims')`nexcept Exception:`n pass"
    foreach ($f in @("__init__.py", "catalog.py")) {
        $path = Join-Path $AnimsDir $f
        if (Test-Path $path) {
            Upload-PicoFile -LocalPath $path -RemotePath "anims/$f"
        }
    }
    # Prefer sound.olbm for song-start; keep song/loading if present
    foreach ($olbm in @("sound.olbm", "song.olbm", "loading.olbm")) {
        $path = Join-Path $AnimsDir $olbm
        if (Test-Path $path) {
            Upload-PicoFile -LocalPath $path -RemotePath "anims/$olbm"
        }
    }
}

Write-Host ""
Write-Host "Files on Pico:"
python -m mpremote connect $Port fs ls

Restart-Pico

Write-Host ""
Write-Host "Done. Toy is running - unplug USB or press reset anytime to restart."
Write-Host "No serial monitor required."
