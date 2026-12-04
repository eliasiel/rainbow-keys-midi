import os
import song_mode

remove = (
    "AllMyLife", "AllYouNeedIsLove", "dance_lights", "disco_parade",
    "dream_clouds", "Everlong", "The-Weeknd-Blinding-Lights",
)
rename = {
    "AxelF": "Axel F",
    "BeatIt": "Beat It",
    "Chick Corea-Spain": "Spain",
    "Dr_Dre_Still_Dre_Ft_Snoop_Dog": "Still Dre",
    "Eminem-The_Real_Slim_Shady": "The Real Slim Shady",
    "Metallica-Enter Sandman": "Enter Sandman",
    "NovemberRain": "November Rain",
    "RingOfFire": "Ring Of Fire",
    "SevenNationArmy": "Seven Nation Army",
    "SuperMarioBrothers": "Super Mario Brothers",
    "SweetChildOfMine": "Sweet Child Of Mine",
    "Symphony-Of-Destruction": "Symphony Of Destruction",
    "funk_factory": "Funk Factory",
    "jungle_parade": "Jungle Parade",
    "linkin_park-numb": "Numb",
    "pirate_adventure": "Pirate Adventure",
    "rock_builder": "Rock Builder",
    "space_quest": "Space Quest",
    "sunny_reggae": "Sunny Reggae",
}
root = "/songs/"
names = os.listdir(root)
assert "catalog.cat" not in names, "Catalog needs updating before edits"
for name in remove:
    assert name + ".sev" in names, name
for old, new in rename.items():
    assert old + ".sev" in names, old
    assert new + ".sev" not in names, new
for old, new in rename.items():
    os.rename(root + old + ".sev", root + new + ".sev")
for name in remove:
    os.remove(root + name + ".sev")
songs = song_mode.list_songs()
assert len(songs) == 20, len(songs)
for label, path, isdir in songs:
    assert os.stat(path)[6] > 0, path
    print(label)
print("VERIFIED", len(songs), "songs")
