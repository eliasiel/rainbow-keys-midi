import time,gc
import song_engine
song_engine.set_pool(bytearray(song_engine.POOL_SIZE))
import kid_midi_toy as app
original=app.Display.read_buttons
start=None
def scripted(self):
    global start
    now=time.ticks_ms()
    if start is None: start=now
    elapsed=time.ticks_diff(now,start)
    if elapsed>14000:
        raise KeyboardInterrupt
    b={"UP":False,"DOWN":False,"*":False,"#":False,"LEFT":False,"RIGHT":False}
    for t in (500,2000,3500,5000):
        if t<=elapsed<t+120: b["DOWN"]=True
    if 7500<=elapsed<7700: b["#"]=True
    return b
app.Display.read_buttons=scripted
try:
    app.main()
except KeyboardInterrupt:
    print("SELECTION TEST FINISHED")
