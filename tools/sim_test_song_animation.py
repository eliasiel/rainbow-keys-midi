"""Real Songs main-loop comparison: animation on/off must emit identical MIDI."""
from pathlib import Path
import tempfile
import types

from test_song_animation import driver, Bus

ROOT = Path(__file__).resolve().parents[1]
harness = ROOT / "tools/sim_test_band_main_loop.py"
source = harness.read_text(encoding="utf-8").split("# =============================== the script")[0]


def run(enabled):
    env = {"__file__": str(harness), "__name__": "song_animation_harness"}
    exec(compile(source,str(harness),"exec"),env)
    K = env["K"]
    K.picokeypad = env["sys"].modules["picokeypad"]
    K.toy_log = env["sys"].modules["toy_log"]
    K._last_mode = K.MODE_PLAY
    engine_factory = env["_SE"].SongEngine
    engines, buses, pictures, animations = [], [], [], []

    def engine(vs):
        obj = engine_factory(vs)
        engines.append(obj)
        return obj

    class PlaybackBus(Bus):
        def writeto(self, addr, data):
            if engines and engines[-1].any_active():
                raise AssertionError("OLED I/O during an active song")
            super().writeto(addr,data)

    class Display(env["Display"]):
        def __init__(self):
            super().__init__()
            bus = PlaybackBus()
            self.oled = driver.SSD1306_I2C(128,64,bus)
            self.oled.text = lambda *a:None
            self.oled.blit = lambda *a:None
            buses.append(bus)
            pictures.append(self.oled)

    K.Display, K.SongEngine = Display, engine
    with tempfile.TemporaryDirectory() as folder:
        from toy_song_anim import SongAnimation
        animation = SongAnimation(enabled,str(Path(folder)/"disable"),str(Path(folder)/"pending"))
        prepare = animation.prepare

        def record_prepare(disp, eng):
            result = prepare(disp,eng)
            animations.append(result)
            return result

        animation.prepare = record_prepare
        K.song_animation = animation
        K.load_song_list = lambda player:(True,[("Funk Factory",str(ROOT/"assets/songs/funk_factory.sev"),False)])
        btn, pad = env["btn"], env["pad"]
        for t in (1500,2500,3500):
            btn(t,60,"UP")  # Piano -> Simon -> Maker -> Songs
        btn(4700,60,"#")
        for p in range(8):
            pad(8000+p*70,40,p)  # toggle the initial part off and arm the others
        pad(9000,40,engines[-1].pick_start_pad() if engines else 3)
        btn(26000,60,"*")  # song list, then Piano
        btn(27500,60,"*")
        env["END"][0] = env["T0"]+29000
        try:
            K.main()
        except env["StopSim"]:
            pass
        assert not [row for row in env["LOGGED"] if row[1] in ("EXC","ERR")]
        assert animations and animations[0] == enabled
        assert not animation.active
        assert not Path(animation.pending_file).exists()
        assert not pictures[-1]._song_scroll_active
        assert not engines[-1].any_active()
        # Simon's random demonstration differs between runs; compare only Songs.
        return [(kind,ch,a,b) for t,kind,ch,a,b in env["player"].log
                if env["T0"]+6300 <= t < env["T0"]+26000]


baseline, animated = run(False), run(True)
assert baseline == animated, "Animation changed the MIDI command sequence"
assert len([e for e in animated if e[0] == "on"]) > 100
print("PASS: identical %d MIDI commands with/without animation; no OLED I/O while songs active; clean exit" % len(animated))
