# Testing

## Host checks

Install `requirements/requirements-audio-test.txt` in a Python 3.10 environment. From the repository root:

```powershell
python -m pytest tests_audio -q
python tools/test_regressions.py
python tools/test_song_maker.py
python tools/test_song_animation.py
python tools/test_maker_display.py
python tools/test_audio_quality_profile.py
python tools/test_easy_loop_timing.py
```

Run each firmware script separately: they provide fake clocks, displays, and MicroPython APIs and can otherwise affect each other's process state.

The last Windows/Python 3.10 run on 2026-12-04 passed all 38 audio tests. Song Maker (7), animation (6), Maker display (2), and audio profile (4) unit tests passed, along with the event-engine and Easy Loop scripted assertions. The audio dependencies also installed successfully in a fresh environment. These are recorded results, not a CI status badge.

## Optional local checks

- `python tools/test_startup.py`: 16 startup integration checks; requires local intro assets.
- `python tools/test_deployment_manifest.py`: two uploader/runtime contract checks; explicitly skipped when the local-only `upload_to_pico.ps1` is absent.
- Other legacy simulations may require private/local fixtures. Check their imports and prerequisites before running them.

## Hardware and mechanical validation

`python hw_tests/run.py` lists physical hardware checks. Individual checks require the assembled board and can drive GPIO or produce sound. Host simulations cannot verify electrical limits, real SPI/I2C timing, sustained audio quality, power consumption, or enclosure fit.

Blender is required to regenerate and export geometry. Python syntax and project-root discovery can be tested independently, but they do not validate Blender output or printer tolerances.
