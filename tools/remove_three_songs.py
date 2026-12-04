import os
import song_mode
names = ("Super Mario Brothers", "Seven Nation Army", "Ring Of Fire")
for name in names:
    os.stat("/songs/" + name + ".sev")
for name in names:
    os.remove("/songs/" + name + ".sev")
songs = song_mode.list_songs()
assert len(songs) == 12
assert not any(label in names for label, path, isdir in songs)
for label, path, isdir in songs:
    print(label)
