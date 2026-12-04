# Enclosure

Blender scripts for the case, internal shelves, component mounts, and printable parts.

## Generate and export

Run from the repository root with Blender installed:

```powershell
blender --background --python enclosure/encloser.py
blender --background old/model/rgb_enclouser.blend --python enclosure/export_print.py
```

The generator uses local reference models and artwork under `old/model/`; these binary assets are not included. Keep that directory in place when using an existing local checkout. Scripts resolve the repository root from their location, a saved blend file, or the working directory. Generated blend/STL files also remain under ignored `old/model/`. An open, saved Blender scene is saved back to its existing location.

`inspect_blend_objects.py` prints object bounds in millimeters for an open scene. `m3_hardware.py` centralizes insert dimensions and print notes. The local bezel-only helper is not distributed.

Geometry generation requires Blender; Python syntax and path-discovery checks alone do not establish print fit. Check dimensions against actual components and insert specifications before printing.

## M3 heat-set insert hardware

All M3 insert bores and screw clearance holes are driven by **`m3_hardware.py`**. Regenerate the Blender model with `encloser.py` after changing constants there.

## Nominal specification

| Item | Specification |
|---|---|
| **Insert (nominal)** | M3 brass heat-set, **4.2 mm OD** |
| **Print bore diameter** | **4.1 mm** |
| **Blind bore depth** | **5.5 mm** |
| **M3 screw clearance** | **3.4 mm diameter** |

Bore diameter is **0.1 mm smaller** than insert OD so knurls grip the wall during installation. Confirm against your supplier’s datasheet before a production print.

## Where inserts go (blind bores)

Every insert pocket uses the **same** print bore: **4.1 mm × 5.5 mm** blind depth.

| Qty | Part | Location | Install |
|---:|---|---|---|
| 4 | `BoxBase` | Corner post tops (fused posts) | Heat-set from **inside** the box |
| 4 | `WallLedges` | Keypad-height brackets | Heat-set from **top** of ledge; glue ledge to box |
| 4 | `WallLedges` | Electronics-height brackets | Same as keypad ledges |
| 4 | `PowerBankBay` | Rear wall of bay shell | Heat-set from **inside** bay |
| 4 | `BoxBaseLid` | Pico bump flange | **Optional** — only if `PICO_COVER_FUSE_TO_LID` is off and `PICO_COVER_SCREWS` is on |

**Typical count:** **16** insert bores (20 if optional Pico lid inserts are enabled).

## Where screws pass through (clearance only)

Clearance holes are **3.4 mm** diameter (M3 shank). No threading in printed parts.

| Qty | Part | Fastens |
|---:|---|---|
| 4 | `BoxBaseLid` | Into corner post inserts |
| 4 | `TopElecShelf` | Into keypad-height wall ledges |
| 4 | `BottomElecShelf` | Into elec-height wall ledges |
| 4 | `BoxBase` (rear) | Into power-bank bay inserts (screw from main cavity) |
| 4 | `PicoCover` | Into lid inserts (optional screw mount only) |

## Assembly notes

1. **Corner posts:** Install four inserts from inside `BoxBase`, then attach `BoxBaseLid` with four M3 screws through the lid corners.
2. **Wall ledges:** Print `WallLedges` STL flat (bores up), heat-set four inserts per bracket height, glue to the shallow guide pockets on the inner front/back walls, then screw `TopElecShelf` / `BottomElecShelf` from the shelf side.
3. **Power bank:** Heat-set four inserts in `PowerBankBay`, mount bay to `BoxBase`, drive four screws through the **back wall of the main box** into those inserts.
4. **Pico (default):** Bump is fused into `BoxBaseLid`; no M3 Pico mount unless you enable separate cover + screws in `encloser.py`.

## Code map

| File | Role |
|---|---|
| `m3_hardware.py` | Constants (mm), site lists, `PRINT_NOTES` text |
| `encloser.py` | Geometry: `_M3_BORE_*`, `SUPPORT_POLE_*`, ledges, PB mount, lid/Pico holes |
| `export_print.py` | Embeds `insert_hardware_print_notes()` in `PRINT_NOTES.txt` |

## Sanity checks (encloser build)

- Warns if print bore ≥ insert OD (weak grip).
- Warns if bore &lt; 3.5 mm (may be hard to install).
- Warns if corner post is too narrow for the bore.
