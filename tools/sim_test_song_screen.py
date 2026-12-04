"""Song-playing card must be drawn before MIDI and never refresh during music."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
harness = ROOT / "tools/sim_test_band_main_loop.py"
source = harness.read_text(encoding="utf-8").split("# =============================== the script")[0]


def run(with_card):
    env = {"__file__": str(harness), "__name__": "song_screen_harness"}
    exec(compile(source,str(harness),"exec"),env)
    K = env["K"]
    K.picokeypad = env["sys"].modules["picokeypad"]
    K.toy_log = env["sys"].modules["toy_log"]
    K.Display = env["Display"]
    K._last_mode = K.MODE_PLAY
    engines, cards = [], []
    factory = env["_SE"].SongEngine

    def make_engine(player):
        obj = factory(player)
        engines.append(obj)
        return obj

    K.SongEngine = make_engine
    real_show = env["FakeOLED"].show

    def guarded_show(oled):
        assert not engines[-1].any_active(), "OLED push interrupted song playback"
        real_show(oled)

    env["FakeOLED"].show = guarded_show
    import toy_ui
    real_card = toy_ui.show_song_playing

    def show_card(disp, engine):
        assert not engine.any_active()
        cards.append((env["_now"][0],len(disp.oled.shows)))
        if with_card:
            real_card(disp,engine)
            assert len(disp.oled.shows) == cards[-1][1]+1

    K.show_song_playing = show_card
    K.cycle_mode = lambda mode,delta:K.MODE_SONG if mode == K.MODE_PLAY else K.MODE_PLAY
    K.load_song_list = lambda player:(True,[("Funk Factory",str(ROOT/"assets/songs/funk_factory.sev"),False)])
    btn,pad = env["btn"],env["pad"]
    btn(1500,60,"DOWN")
    btn(2500,60,"#")
    pad(6000,50,3)   # last part off
    pad(7200,50,0)   # restart: must preload card again while silent
    pad(11000,50,1)  # add part: no OLED update
    btn(14500,60,"*")
    btn(15500,60,"*")
    env["END"][0] = env["T0"]+17000
    try:
        K.main()
    except env["StopSim"]:
        pass
    assert len(cards) == 2
    assert not [row for row in env["LOGGED"] if row[1] in ("EXC","ERR")]
    assert not engines[-1].any_active()
    # Guard the helper against accidental mid-song calls too.
    engine = engines[-1]
    engine.active[0] = True
    oled = env["DISP"][-1].oled
    before = len(oled.shows)
    real_card(env["DISP"][-1],engine)
    assert len(oled.shows) == before
    engine.active[0] = False
    # Ignore random Simon demonstrations outside Song mode (none in this route).
    return [(kind,ch,a,b) for _,kind,ch,a,b in env["player"].log]


baseline, card = run(False), run(True)
assert baseline == card, "Static song screen changed MIDI commands"
print("PASS: card preloaded on start/restart, no OLED pushes during music, identical %d MIDI commands" % len(card))
