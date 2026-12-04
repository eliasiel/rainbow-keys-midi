import os
names = ("Funk Factory", "Jungle Parade", "Pirate Adventure", "Rock Builder", "Space Quest", "Sunny Reggae")
if "band_songs" not in os.listdir("/"):
    os.mkdir("/band_songs")
for name in names:
    src = "/songs/" + name + ".sev"
    dst = "/band_songs/" + name + ".sev"
    os.stat(src)
    assert name + ".sev" not in os.listdir("/band_songs")
for name in names:
    os.rename("/songs/" + name + ".sev", "/band_songs/" + name + ".sev")
import song_mode
songs = song_mode.list_songs()
assert len(songs) == 15
for name, path, isdir in songs:
    print(name)
