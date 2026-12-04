# Offline tests: python/mpremote is a recording function, never a serial device.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path $PSScriptRoot -Parent
$FixtureRoot = Join-Path ([IO.Path]::GetTempPath()) ("rainbow-intro-upload-" + [guid]::NewGuid())
$ExpectedRoot = [IO.Path]::GetFullPath($FixtureRoot)
New-Item -ItemType Directory -Path (Join-Path $FixtureRoot "src") | Out-Null
New-Item -ItemType Directory -Path (Join-Path $FixtureRoot "assets\intro") | Out-Null
Copy-Item -LiteralPath (Join-Path $RepoRoot "upload_to_pico.ps1") -Destination $FixtureRoot
foreach ($name in @("toy_const.py", "toy_maker.py", "toy_song_anim.py", "song_engine.py", "toy_anims.py", "toy_startup.py", "toy_ui.py", "kid_midi_toy.py")) {
    # Only existence is required by the uploader; no Python code is run here.
    Set-Content -LiteralPath (Join-Path $FixtureRoot "src\$name") -Value "# test fixture"
}
foreach ($name in @("startup_rgb.py", "rainbow_keys_intro.sev", "rainbow_keys_intro.olbm")) {
    Copy-Item -LiteralPath (Join-Path $RepoRoot "assets\intro\$name") -Destination (Join-Path $FixtureRoot "assets\intro")
}

$global:IntroUploadCalls = [Collections.Generic.List[object]]::new()
$global:IntroProbeState = "PRESENT"
$global:IntroResetFails = $false
$global:IntroProbeFails = $false

function global:python {
    $parts = @($args)
    $global:IntroUploadCalls.Add($parts)
    $global:LASTEXITCODE = 0
    if ($parts -contains "exec") {
        if ($global:IntroProbeFails) {
            $global:LASTEXITCODE = 1
        } else {
            Write-Output $global:IntroProbeState
        }
    }
    if ($parts -contains "reset" -and $global:IntroResetFails) {
        $global:LASTEXITCODE = 1
    }
}

function Assert-True($Value, [string]$Message) {
    if (-not $Value) { throw "FAIL: $Message" }
    Write-Host "ok: $Message"
}

function Invoke-Fixture {
    $global:IntroUploadCalls.Clear()
    & (Join-Path $FixtureRoot "upload_to_pico.ps1") -IntroOnly *> $null
}

function Upload-Targets {
    @($global:IntroUploadCalls | Where-Object { $_ -contains "cp" } | ForEach-Object { $_[-1] })
}

try {
    Invoke-Fixture
    $targets = @(Upload-Targets)
    Assert-True ($targets.Count -eq 10) "eight code files including mode dependencies and two boot assets uploaded"
    Assert-True ($targets -contains ":startup_rgb.py" -and $targets -contains ":rainbow_keys_intro.sev") "RGB and SEV go to flash root"
    Assert-True ($targets -notcontains ":rainbow_keys_intro.olbm") "existing OLED pack preserved"
    $allowed = @(
        ":song_engine.py", ":toy_anims.py", ":toy_startup.py", ":toy_ui.py", ":kid_midi_toy.py",
        ":toy_const.py", ":toy_maker.py", ":toy_song_anim.py",
        ":startup_rgb.py", ":rainbow_keys_intro.sev", ":rainbow_keys_intro.olbm"
    )
    Assert-True (@($targets | Where-Object { $_ -notin $allowed }).Count -eq 0) "intro-only upload cannot copy songs, catalogs or preview assets"
    Assert-True (@($global:IntroUploadCalls | Where-Object { $_ -contains "reset" }).Count -eq 1) "one reset after successful upload"

    $global:IntroProbeState = "MISSING"
    Invoke-Fixture
    $targets = @(Upload-Targets)
    Assert-True ($targets.Count -eq 11 -and $targets -contains ":rainbow_keys_intro.olbm") "OLED pack copied only when absent"

    # All file removals are within this explicitly created temporary fixture.
    Remove-Item -LiteralPath (Join-Path $FixtureRoot "assets\intro\rainbow_keys_intro.olbm")
    Invoke-Fixture
    Assert-True (@(Upload-Targets).Count -eq 10) "missing optional OLED asset allows legacy fallback"

    $global:IntroResetFails = $true
    $failed = $false
    try { Invoke-Fixture } catch { $failed = $_.Exception.Message -like "*reset FAILED*" }
    Assert-True $failed "reset failure is reported"
    $global:IntroResetFails = $false

    $global:IntroProbeFails = $true
    $failed = $false
    try { Invoke-Fixture } catch { $failed = $_.Exception.Message -like "*Cannot check*" }
    Assert-True $failed "probe failure stops deployment"
    Assert-True (@($global:IntroUploadCalls | Where-Object { $_ -contains "reset" }).Count -eq 0) "failed probe cannot announce successful reboot"
    $global:IntroProbeFails = $false

    # A valid header with a truncated payload must fail BEFORE any mpremote call.
    $sev = Join-Path $FixtureRoot "assets\intro\rainbow_keys_intro.sev"
    $bytes = [IO.File]::ReadAllBytes($sev)
    [IO.File]::WriteAllBytes($sev, $bytes[0..99])
    Invoke-Fixture
    Assert-True ($global:IntroUploadCalls.Count -eq 0) "bad SEV rejected before touching the device"

    Copy-Item -LiteralPath (Join-Path $RepoRoot "assets\intro\rainbow_keys_intro.sev") -Destination $sev
    Remove-Item -LiteralPath (Join-Path $FixtureRoot "src\toy_startup.py")
    Invoke-Fixture
    Assert-True ($global:IntroUploadCalls.Count -eq 0) "missing dependency rejected before touching the device"
    Write-Host "ALL OK (offline upload simulation)"
} finally {
    Remove-Item -LiteralPath Function:\python
    # Verify the absolute target is exactly our generated fixture before deletion.
    $resolved = [IO.Path]::GetFullPath($FixtureRoot)
    $tempParent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
    if ($resolved -eq $ExpectedRoot -and $resolved.StartsWith($tempParent, [StringComparison]::OrdinalIgnoreCase) -and
        (Split-Path $resolved -Leaf).StartsWith("rainbow-intro-upload-")) {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
