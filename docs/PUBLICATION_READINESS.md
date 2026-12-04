# Publication readiness — 2026-12-04

## Current status

**PUBLISHED PRIVATE**, with final source checks completed below. The owner approved original-source publication and MIT licensing, and clarified that GitHub is the intended hosting service. The owner explicitly approved adding two supplied prototype photographs and pushing to the proposed private GitHub repository. Created https://github.com/eliasiel/rainbow-keys-midi as private, pushed `main`, and verified the remote commit and both image files. Photo commit: `c29b6f777085ec1e5e961bae9d397f3992210e2c`. This is a source prototype, not a certified hardware release.

## Resolved findings

- **P01 INFO — Third-party notices:** retained upstream MicroPython and Pimoroni MIT notices in `LICENSES/`, referenced from the derived drivers. Exact historical source commits are not asserted. See [third-party review](THIRD_PARTY_REVIEW.md).
- **P02 INFO — Owner license:** owner approved MIT for original software; added `LICENSE`. External payloads/media are not relicensed.
- **P03 INFO — Asset exclusion:** all external assets, generated media, archives, models, logs, environments and design binaries are ignored and retained locally. No project history contains them.
- **P04 INFO — Vendor payload isolation:** identical MIDI patch arrays were extracted from two modules into ignored `src/vs1053_patch.py`. Loaders import the original payload at use time; full upload checks its presence. Vendor redistribution terms remain unverified, so the payload is not included in publication. No functionality was intentionally changed for the existing local installation.
- **P05 INFO — Deployment contract:** added missing runtime modules, mapped the six local Band Builder files to title-cased names under `/band_songs`, checked local SEV signatures and runtime catalog equality, and added offline regression checks. Upload was not executed.
- **P06 INFO — Host regressions repaired:** I2C display writes are guarded during autonomous scrolling; explicit display reinitialization stops scrolling and clears the guard. All six existing animation tests pass. The song-engine regression suite now generates original temporary fixtures instead of requiring private music and stale names. Timing, controller restoration, shared-channel muting, short reads, buffer reuse, and event truncation assertions pass.
- **P07 INFO — Portability/syntax:** removed personal project paths from Blender discovery and the audio example, fixed the stray token in a legacy SD probe, and preserved all ambiguous files.

## Remaining limitations (not represented as passes)

- **WARNING:** physical audio, GPIO/bus timing, power budget, board firmware version, real-device upload, and enclosure fit remain unverified in this session. No device was flashed and no hardware test was run.
- **WARNING:** Blender is unavailable on PATH; full geometry regeneration and STL export were not run. Six isolated project-path discovery cases passed previously.
- **WARNING:** the startup suite requires ignored local intro fixtures. The source checkout does not contain media or the vendor MIDI patch and is not deployable until those prerequisites are supplied locally under appropriate terms.
- **WARNING:** optional ML/model downloads, GPU operation, vulnerability auditing of every transitive package, and all experimental bench scripts were not tested. Base host dependency installation was checked in a new environment.
- **INFO:** GitHub authentication is complete as `eliasiel`. Authentication does not itself create a repository or approve public visibility.

## Validation

Environment: Windows; new Python 3.10 `.venv-publication`, installed from `requirements/requirements-audio-test.txt`. Existing audio and MuScriptor environments were retained.

- PASS: clean base/test dependency installation; `pip check` reports no broken requirements.
- PASS: `python -m pytest tests_audio -q` — 38 tests in 89.67 seconds in the fresh environment. Earlier source-only copy also passed 38 tests.
- PASS: `tools/test_song_animation.py` — 6 tests.
- PASS: `tools/test_song_maker.py` — 7 tests.
- PASS: `tools/test_audio_quality_profile.py` — 4 tests.
- PASS: `tools/test_startup.py` — 16 tests using local assets.
- PASS: `tools/test_maker_display.py` — 2 tests; also verified without assets.
- PASS: `tools/test_deployment_manifest.py` — 2 contract tests.
- PASS: `tools/test_regressions.py` and `tools/test_easy_loop_timing.py` — scripted assertions.
- PASS: a fresh source-only copy, without ignored media or vendor payload, passed the regression, animation, Song Maker, Maker display, audio profile, Easy Loop, and deployment-manifest scripts. Startup RGB imports were deferred to the startup suite so other host suites can reuse fakes without private fixtures.
- WARNING: initial staged `git diff --cached --check` reports existing trailing-whitespace/blank-line issues. These were retained rather than applying unrelated bulk formatting; they do not affect the passing syntax/host checks.
- PASS: firmware AST syntax and PowerShell upload parsing; six band mappings match runtime and local SEV assets.
- Gitleaks 8.30.1: installed and run locally with full redaction on an exact source-candidate copy. Its sole initial match was a verified Blender object/STL export mapping, not a credential. A documented single-line `gitleaks:allow` annotation handles that false positive; final scan exited 0 with no leaks across 182 candidate files (~1.27 MB).
- NOT RUN: device operation, Blender rendering/export, optional model inference, exhaustive security/legal certification.

## Audit coverage

Initial inventory: 65,086 non-Git files, approximately 6.46 GB. Most bytes were environments, models, media, and archived experiments. No root Git repository existed initially; eight nested Git locations under `old/` were found and excluded. Those nested histories/remotes/reflogs are not publication candidates and were not cleared.

All candidate text files were decoded and screened, and candidate Python was syntax parsed. Entry points, configuration, module relationships, critical playback/storage behavior, deployment, tests, and path discovery received focused inspection. This is not a claim of line-by-line semantic review of every function. Excluded binaries, archives, workbook metadata, private media, model files, and environment contents are not cleared for later redistribution. No project content was uploaded to a scanning service. [REVIEWED_FILES.txt](REVIEWED_FILES.txt) lists the publication candidates.

## Files changed or excluded

Added README/architecture, hardware guide, asset policy, attribution review, portfolio copy, readiness report, file inventory, MIT license, upstream notices, deployment contract tests and `.gitignore`. Repaired portability, syntax, upload module omissions, Band Builder mapping, display guarding, and asset-dependent regression fixtures. Moved vendor words into a local ignored module; compared both original copies for equality before extraction. No local assets or legacy files were deleted. Existing dependency manifests were not changed.

Excluded: `assets/`, `old/`, `backups/`, `logs/`, `audio_examples/`, `output*/`, `tools/deploy/`, environments, wheels, editor configuration, bench captures, binary media/design files, credentials patterns and `src/vs1053_patch.py`. No root tracked-file exclusions or history rewrite were necessary.

## GitHub CLI setup

Installed GitHub CLI 2.106.1 from the official portable release, verified against GitHub's SHA-256 checksum manifest, at `%LOCALAPPDATA%/Programs/GitHubCLIPortable/bin/gh.exe`; its directory was added to user PATH. The Windows package-manager attempt stalled and was canceled. `gh --version` succeeded; `gh auth status` confirms the active GitHub account `eliasiel`, using the OS keyring and HTTPS Git operations. Sign-in uses `gh auth login --hostname github.com --web --git-protocol https`, followed by `gh auth status`. No GitLab project or remote was created; the previously installed GitLab CLI is unused. Gitleaks 8.30.1 remains available for local scans. Credentials belong in the OS credential store, never in source or chat.

## Concrete publication proposal

- Destination: GitHub repository [`eliasiel/rainbow-keys-midi`](https://github.com/eliasiel/rainbow-keys-midi), created and verified private.
- Visibility: private; branch: `main`.
- Include: explicit source/test/tool/documentation/dependency/license candidate list in the manifest.
- Exclude: local media, vendor payload, environments and archives described above.
- License: MIT for original software; preserve upstream notices.
- Git: `main` tracks `origin/main` at the approved GitHub repository. Initial source and photo commits were pushed. No force-push, history rewrite, or branch deletion.
- Initial commit title: `Prepare Rainbow Keys prototype for portfolio review` after final staged-content verification.

The owner approved the named private destination and requested adding the supplied photos and pushing. That publication is complete. No public visibility change was requested or performed. Portfolio description/topics, release draft, CV/LinkedIn copy and demonstration outline are in [PORTFOLIO.md](PORTFOLIO.md).

## Approved photo addition

Added two owner-supplied prototype photographs to the README with specific `.gitignore` exceptions. Both retain their exact original bytes. JPEG metadata inspection found no EXIF or GPS; visible images show hardware on a tabletop. This addition is explicitly approved along with the private GitHub push. Original hardware validation limitations remain unchanged.

## Remote verification

Verified GitHub `main` matched the pushed photo commit. GitHub Contents API returned README and both JPEG files with expected byte sizes (164,327 and 267,263). GitHub repository metadata confirmed private visibility. A documentation-only follow-up records completion.

## Documentation organization update

Moved root supporting Markdown guides into `docs/` and root dependency manifests into `requirements/`; `README.md` and `LICENSE` stay at the root. Third-party TXT notices remain in `LICENSES/`. Updated links and installation commands. At the owner's request, `upload_to_pico.ps1` is now ignored and removed from the current tracked tree while retained locally. Its contract tests run locally and explicitly skip when the uploader is absent. Previous commits retain their original files; history was not rewritten.
