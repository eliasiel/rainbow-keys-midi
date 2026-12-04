import bpy
import math
import os
import bmesh
from collections import deque


def _project_dir():
    """Folder that contains encloser.py. Blender Text Editor sets __file__ inside the .blend."""
    fallback = os.getcwd()
    seeds = []
    if "__file__" in globals():
        seeds.append(os.path.abspath(__file__))
    blend = getattr(bpy.data, "filepath", "") or ""
    if blend:
        seeds.append(os.path.abspath(blend))
    seeds.append(fallback)
    for seed in seeds:
        path = seed
        marker = path.lower().find(".blend")
        if marker != -1:
            path = os.path.dirname(path[:marker] + ".blend")
        elif os.path.isfile(path):
            path = os.path.dirname(path)
        cur = path
        for _ in range(8):
            if os.path.isfile(os.path.join(cur, "enclosure", "encloser.py")):
                return cur
            if (os.path.basename(cur) == "enclosure"
                    and os.path.isfile(os.path.join(cur, "encloser.py"))):
                return os.path.dirname(cur)
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
    return fallback


PROJECT_DIR = _project_dir()
BLEND_SAVE_PATH = os.path.join(PROJECT_DIR, "old", "model", "rgb_enclouser.blend")

# ============================================================
# ENCLOSURE FOR PIMORONI PICO RGB KEYPAD BASE + OLED
# ============================================================

# --- PICO RGB KEYPAD BASE (reference dimensions) ---
KEYPAD_LENGTH = 10.1   # 101mm (X dimension)
KEYPAD_WIDTH = 6.0     # 60mm (Y dimension)
KEYPAD_HEIGHT = 1.3    # 13mm assembled RGB keypad (PCB + keys)
HEADER_HEIGHT = 1.1    # 11mm gap: 8.5mm socket + 2.5mm Pico pin spacer
PCB_THICKNESS = 0.16   # 1.6mm base board

# --- SOCKET HEADERS (2 rows, the Pico plugs in on top of the base) ---
KEYPAD_HEADERS_ENABLED = True
HEADER_PIN_PITCH = 0.254      # 2.54mm pitch
HEADER_PIN_COUNT = 20         # 20 pins per row
HEADER_ROW_SPACING = 1.778    # 17.78mm between the two rows (Pico pin spacing)
HEADER_BODY_WIDTH = 0.254     # 2.54mm wide strip
# The base breaks out the Pico pins again on a row outboard of each socket
BREAKOUT_HEADERS_ENABLED = True
BREAKOUT_ROW_SPACING = 2.286  # 22.86mm apart (one pitch outboard of the sockets)

# --- BOX DIMENSIONS (cm) ---
# Height calculation: floor + platform + header + keypad + clearance
# Keypad is 101mm x 60mm, need room for OLED and margins
BOX_LENGTH = 18.5      # X dimension (185mm) - fits keypad + OLED + margins
BOX_WIDTH = 13.5       # Y dimension (135mm) — wider than tall so it sits like a toy, not a tower
BOX_HEIGHT = 10.0      # Z dimension (100mm)
BOX_WALL = 0.2         # Wall thickness (2mm)
BOX_FLOOR = 0.4        # Floor thickness (4mm)
BOX_CORNER_RADIUS = 0.3  # Corner radius (3mm) for rounded edges

# --- LID ---
LID_THICKNESS = 0.16   # 1.6mm — thin enough for 10mm keys to stand proud; ribs carry the span
LID_GAP = 0.0          # Gap between box and lid for viewing
# --- Corner support posts (rounded pillars integrated into BoxBase) ---
# Sized relative to BOX_* below; units cm unless noted.
POST_WIDTH = 0.85                # X leg at each corner (~8.5 mm, > wall)
POST_DEPTH = 0.85                # Y leg at each corner
POST_HEIGHT = None             # None = auto from floor to (rim - POST_TOP_BELOW_RIM)
POST_TOP_BELOW_RIM = 0.30      # 3mm — post top sits below the box rim (a bit lower)
POST_EXTERIOR_ROUND = 0.18       # 1.8 mm bevel — simple rounded block corners
POST_ROUND_SEGMENTS = 3          # bevel segments (3 = simple, 6 = smoother)
CORNER_RADIUS = POST_EXTERIOR_ROUND
SCREW_HOLE_DIAMETER = 0.34       # M3 screw shank (lid stays solid; screw into insert in post)
SCREW_HEAD_DIAMETER = 0.65
SCREW_HEAD_DEPTH = 0.10
WALL_THICKNESS = BOX_WALL
# Insert depth from rim — set with INSERT_HARDWARE below (insert length + slack).
SUPPORT_POLE_INSERT_DEPTH = None
# Corner posts are built directly on BoxBase (no separate Support_Pole objects).
SUPPORT_POLE_COLLECTION = "Support_Poles"  # removed if present; legacy cleanup only
SUPPORT_POLE_FUSE_INTO_BOX = True

LID_WALL_SNAP = False
LID_MOUNT_ENABLED = True
LID_CORNER_SCREW_HOLES = True    # 4x M3 clearance holes aligned to corner insert posts
LID_SCREW_CLEAR_DIA = SCREW_HOLE_DIAMETER  # 3.4 mm (M3)
LID_SCREW_COUNTERSINK = False    # through-holes only; set True for flat-head seats
LID_SCREW_COUNTERSINK_DIA = SCREW_HEAD_DIAMETER
LID_SCREW_COUNTERSINK_DEPTH = SCREW_HEAD_DEPTH
LID_INSERT_POLE_DIA = max(POST_WIDTH, POST_DEPTH)

# Short clip housings at the inner rim only (not full-height poles)
LID_SNAP_CATCH_INTO = 0.42         # 4.2mm off the front/back wall
LID_SNAP_CATCH_ALONG = 0.85        # 8.5mm along the wall
LID_SNAP_CATCH_H = 0.90            # 9mm down from the rim
LID_RIB_ENABLED = True
LID_RIB_HEIGHT = 0.20              # 2.0mm underside ribs (keep the thin lid from sagging)
LID_RIB_WIDTH = 0.28               # 2.8mm
LID_RIB_INSET = 1.05               # 10.5mm in from the outer edge
LID_RIB_KEEP = 0.20                # 2mm XY keepout around keypad / OLED / snaps

# --- LID BUMP (raised cover over the Pico, which stands above the lid) ---
LID_BUMP_ENABLED = True
LID_BUMP_MARGIN = 0.3      # 3mm clearance around the Pico footprint
LID_BUMP_EXTRA_WIDTH = 0.80  # 8mm, all on the side away from the keypad grid
LID_BUMP_CLEARANCE = 1.0   # 10mm clearance above the Pico (folded jumpers)
LID_BUMP_WALL = 0.2        # 2mm wall thickness
LID_BUMP_USB = True        # Slot in the bump's back wall for the USB port
LID_BUMP_CORNER_RADIUS = 0.0   # 0 = sharp rect cavity/USB (bevel after hollow causes draft artifacts)
PICO_COVER_FUSE_TO_LID = True   # Pico bump + logo are one mesh with BoxBaseLid (no separate cover)
PICO_COVER_SCREWS = False       # only if PICO_COVER_FUSE_TO_LID is False
PICO_COVER_SNAP = False         # only if PICO_COVER_FUSE_TO_LID is False

# Cantilever snaps. Units are cm (0.040 = 0.40mm). Tune per mechanism.
SNAP_TAB_THICKNESS = 0.10       # 1.0mm — Pico / power-bank default
SNAP_TAB_LENGTH = 0.52          # 5.2mm cantilever
SNAP_TAB_WIDTH = 0.60           # 6.0mm along the wall
SNAP_HOOK_DEPTH = 0.06          # 0.6mm outward catch
SNAP_ENGAGE_DEPTH = 0.08        # 0.8mm hook shelf
SNAP_LEAD_IN = 0.10             # 1.0mm / ~45° press-on ramp (no supports)
SNAP_TAB_OVERLAP = 0.24         # 2.4mm root into the parent wall
SNAP_TAB_CORNER_INSET = 0.70    # 7mm from the inner corners along +Y
SNAP_RELEASE_GAP = 0.10         # 1.0mm fingernail undercut
SNAP_RELEASE_WIDTH = 0.90       # 9mm undercut length
SNAP_TAB_ROOT_FILLET = 0.06     # 0.6mm extra at the root (spreads stress)
LID_SNAP_TAB_THICKNESS = 0.12   # 1.2mm — slightly stiffer lid tabs
LID_SNAP_TAB_LENGTH = 0.58      # 5.8mm flex length
LID_SNAP_CLEARANCE = 0.040      # 0.40mm FDM air gap, main lid
PICO_SNAP_CLEARANCE = 0.035     # 0.35mm Pico cover
POWER_BANK_SNAP_CLEARANCE = 0.040  # 0.40mm power-bank door
SNAP_ALIGN_DIA = 0.20           # 2.0mm Pico-cover guide posts
SNAP_ALIGN_HEIGHT = 0.34        # 3.4mm — seats before the hooks engage
SNAP_ALIGN_HOLE_DIA = 0.27      # 2.7mm sockets (0.7mm clearance)
SNAP_ALIGN_BOSS_DIA = 0.50      # 5.0mm pad so the socket is not a thin wall

# Small printable coupons that use the same snap/USB/OLED parameters
PROTOTYPE_MODE = False

# Drop reference electronics before save (fit checks still use them during the build)
PRINT_MODE = True
PRINT_DROP_OBJECTS = ("PicoRGBKeypad", "Pico")
# Parent printable siblings under BoxBase (keeps world pose; one object to move in the viewport).
ASSEMBLY_PARENT_TO_BOX = True
ASSEMBLY_PARENT_NAMES = (
    "BoxBaseLid", "TopElecShelf", "BottomElecShelf", "WallLedges", "PowerBankBay", "PowerBankLid",
)

# --- RGB KEYPAD (millimeters; the scene itself stays in centimeters) ---
# Verified on a 1:1 paper template. Do not derive these from a photo.
# Scene geometry uses centimeters, so each value is divided by 10 at use.
# STL export multiplies the centimeter scene by 10.
BUTTON_SIZE = 10.0       # silicone button face, mm
OPENING_SIZE = 10.6      # lid opening, mm (0.3 mm clearance per side)
PITCH = 15.0             # center-to-center, mm, both axes
ROWS = 4
COLUMNS = 4
# None = enclosure lid position computed below. Or (x_mm, y_mm) to override.
GRID_CENTER = None
GRID_ENABLED = True
GRID_ROWS = ROWS
GRID_COLS = COLUMNS
GRID_EDGE_MARGIN = 0.70
GRID_ON_RIGHT = True   # +X end; that is the LEFT side of the last screenshot
GRID_CENTER_SHIFT = -2.3       # slide pads + Pico toward the lid middle

# --- OLED MODULE (packed next to the pads) ---
OLED_ENABLED = True
OLED_BOARD_WIDTH = 4.46
OLED_BOARD_HEIGHT = 2.75
OLED_SCREEN_WIDTH = 2.5
OLED_SCREEN_HEIGHT = 1.4
OLED_SCREEN_X_OFFSET = 0.7     # screen on the pad-facing side
OLED_LEFT_MARGIN = 2.6         # unused when OLED_PAD_GAP is set
OLED_PAD_GAP = 1.20            # 12mm between the keypad PCB and the OLED board
OLED_SCREW_HOLES = True
OLED_SCREW_DIA = 0.3
OLED_SCREW_INSET_X = 0.25
OLED_SCREW_INSET_Y = 0.25
# One window, not a screen hole plus a button slot.
# Largest rect that leaves 1.5 mm of plastic around each mounting hole.
OLED_WINDOW_LIP = 0.15
OLED_WINDOW_WIDTH = (
    OLED_BOARD_WIDTH
    - 2 * (OLED_SCREW_INSET_X + OLED_SCREW_DIA / 2 + OLED_WINDOW_LIP))
OLED_WINDOW_HEIGHT = (
    OLED_BOARD_HEIGHT
    - 2 * (OLED_SCREW_INSET_Y + OLED_SCREW_DIA / 2 + OLED_WINDOW_LIP))
OLED_BUTTONS_ENABLED = False

# --- OLED FRONT BEZEL (separate printable trim; mm — measure module, then adjust) ---
OLED_BEZEL_ENABLED = True
# Mockup-style side rails, thin horizontal trim, one unobstructed window.
# The original 52x42 / 43x34 opening would contain the photographed screws.
# A 3mm left rail cannot enclose a 3mm hole plus the required inner web.
BEZEL_OUTER_W = 48.0         # wider trim keeps measured 40mm screw span enclosed
BEZEL_OUTER_H = 30.0
LEFT_BORDER = 6.0
RIGHT_BORDER = 8.0
TOP_BORDER = 2.0
BOTTOM_BORDER = 2.0
BEZEL_INNER_W = BEZEL_OUTER_W - LEFT_BORDER - RIGHT_BORDER
BEZEL_INNER_H = BEZEL_OUTER_H - TOP_BORDER - BOTTOM_BORDER
BEZEL_THICKNESS = 1.8
OUTER_CORNER_RADIUS = 2.0
INNER_CORNER_RADIUS = 1.0
SCREW_HOLE_DIA = 3.0           # OLED bezel clearance (M2.5/M3 self-tapper)
# User-confirmed center-to-center distances: 4cm horizontal, 2.38cm vertical.
# The 34x26mm clear opening and its position still need a physical fit check.
# None still permits an undrilled preview.
SCREW_X_SPACING = 40.0
SCREW_Y_SPACING = 23.8
BEZEL_SCREW_SPACING_CONFIRMED = True
BEZEL_MEASUREMENTS_CONFIRMED = False
# Pattern center relative to OUTER bezel center, mm (+X right, +Y top).
SCREW_CENTER_X_OFFSET = -1.0
SCREW_CENTER_Y_OFFSET = 0.0
BEZEL_MIN_INNER_WEB = 1.5     # hole edge to opening, mm (use 2.0 if space permits)
BEZEL_MIN_OUTER_WEB = 0.8     # hole edge to outside, mm
# Screws pass through the side rails, not the thin top/bottom strips.
BEZEL_CORNER_ARC_SEG = 6
BEZEL_COLOR = (0.018, 0.018, 0.018, 1.0)
# Extra shift of bezel center vs OLED board center (mm). Measure if screw pattern is not centered on the PCB.
BEZEL_XY_OFFSET_MM = (1.0, 0.0)  # keeps the photo-based screw/window center at board center
BEZEL_EXPORT_STL = True          # write old/model/stl/10_oled_bezel.stl after the build (export_print.py)

# --- USB-C CUTOUT (back wall + Pico cover) ---
USB_ENABLED = True
USB_WIDTH = 0.98          # 9.8mm — USB-C housing, not just the metal tongue
USB_HEIGHT = 0.48         # 4.8mm
USB_COVER_SLACK = 0.10    # 1.0mm extra in the Pico-cover slot
USB_COVER_CHAMFER = 0.0   # keep USB opening a plain rectangle
USB_Z_TRIM = 0.0          # Fine-tune the derived height (+ = up)
USB_X_OFFSET = None            # None = follow the Pico

# --- RASPBERRY PI PICO (separate model, sits on top of the keypad) ---
PICO_ENABLED = True
# Real board model; the block below is only a fallback if this file is missing.
PICO_MODEL_PATH = os.path.join(PROJECT_DIR, "old", "model", "Raspberry Pi Pico.blend")
PICO_MODEL_OBJECT = "Raspberry Pi Pico"
PICO_MODEL_SCALE = 100.0   # Blend is modelled in metres, this script uses cm
PICO_LENGTH = 5.1          # 51mm (Y dimension, USB end toward back wall)
PICO_WIDTH = 2.1           # 21mm (X dimension)
PICO_THICKNESS = 0.39      # 3.9mm overall: 1mm PCB + USB-C connector on top
PICO_PCB_THICKNESS = 0.1   # 1mm bare board
PICO_USB_WIDTH = 0.9       # 9mm connector shell
PICO_USB_DEPTH = 0.75      # 7.5mm along the board
PICO_USB_OVERHANG = 0.15   # Connector sticks 1.5mm past the board edge

# --- TOGGLE BUTTON CUTOUT (side wall) ---
TOGGLE_ENABLED = True
TOGGLE_WIDTH = 1.2           # 12mm — short side of panel switch + clearance
TOGGLE_HEIGHT = 3.2          # 32mm — long side of panel switch + clearance
TOGGLE_Z_OFFSET = 0.50  # 5mm above the floor — lower side wall
TOGGLE_X_OFFSET = 0.0
TOGGLE_SIDE = 'RIGHT'

# --- POWER BANK (back wall, below the Pico) ---
# 120 x 74 x 25mm pack, laid on its side (90°) so 12cm runs along the back.
# The bay hangs a little below the floor.
POWER_BANK_ENABLED = True
POWER_BANK_WIDTH = 12.0         # X, 12cm along the back, centered on the wall
POWER_BANK_HEIGHT = 7.4         # Z, 74mm (hangs below the 50mm box)
POWER_BANK_DEPTH = 2.5          # Y, 25mm out from the back wall
POWER_BANK_WALL = 0.2           # 2mm shell
POWER_BANK_LID_THICKNESS = 0.25 # 2.5mm flat door (glue or tape to bay)
POWER_BANK_LID_LIP = 0.15       # 1.5mm overlap on the bay rim
POWER_BANK_LID_SNAP = False     # no snap tabs — flat inner/outer faces for printing
POWER_BANK_LID_BEVEL = False    # sharp corners on the door (bay may still be beveled)
POWER_BANK_CABLE_W = 0.90       # 9mm cable slot
POWER_BANK_CABLE_H = 0.50       # 5mm
POWER_BANK_CABLE_CHANNEL = 1.10 # 11mm into the bay so the cable is not bent at the wall
POWER_BANK_CORNER_RADIUS = 0.25
POWER_BANK_GUSSET_ENABLED = False
POWER_BANK_BLEND_TO_BOX = False  # off — cheek/strip unions caused back-wall artifacts
POWER_BANK_BLEND_WIDTH = 0.35
POWER_BANK_BLEND_BACK_STRIP = False
POWER_BANK_GUSSET_THICKNESS = 0.90  # 9mm 45° XY reach at the bay/box joint
POWER_BANK_GUSSET_HEIGHT = 6.00     # 60mm along Z (prints as a vertical fin)
POWER_BANK_DOOR_RIB = 0.0       # 0 = flat inside face (no perimeter rib)
POWER_BANK_DOOR_RIB_INSET = 0.55  # used only if POWER_BANK_DOOR_RIB > 0
# Pass-through in the back wall: battery bay -> main box -> toggle
POWER_BANK_SWITCH_HOLE = True
POWER_BANK_SWITCH_HOLE_W = 0.80  # 8mm
POWER_BANK_SWITCH_HOLE_H = 0.60  # 6mm
# === HEAT-SET INSERT HARDWARE (cm in code, mm here) ===
# Print bore OD = insert OD + oversize (slightly larger than the insert for press-fit).
# Verify against YOUR insert datasheet before printing.
#
# | Location              | Insert OD | Print bore | Bore depth              | Screw pass |
# |-----------------------|-----------|------------|-------------------------|------------|
# | All M3 insert sites   | 4.0 mm    | 3.6–3.8 mm | insert length + 0.3–0.5 | 3.4 mm     |
#
# Heat-set: printed hole smaller than insert OD so knurls melt/grip (not 4.1 for 4.0 OD).
INSERT_HARDWARE_M3_INSERT_OD_MM = 4.0
INSERT_HARDWARE_M3_INSERT_LENGTH_MM = 5.0
INSERT_HARDWARE_M3_BORE_DIA_MM = 3.7
INSERT_HARDWARE_M3_BORE_DEPTH_SLACK_MM = 0.4
INSERT_HARDWARE_M3_BORE_DEPTH_MM = (
    INSERT_HARDWARE_M3_INSERT_LENGTH_MM + INSERT_HARDWARE_M3_BORE_DEPTH_SLACK_MM)
INSERT_HARDWARE_M3_SCREW_CLEAR_DIA_MM = 3.4
INSERT_HARDWARE_M3_POST_OD_MM = 8.0

_M3_BORE_CM = INSERT_HARDWARE_M3_BORE_DIA_MM / 10.0
_M3_BORE_DEPTH_CM = INSERT_HARDWARE_M3_BORE_DEPTH_MM / 10.0
SUPPORT_POLE_INSERT_DEPTH = _M3_BORE_DEPTH_CM
SUPPORT_POLE_INSERT_DIA = _M3_BORE_CM
LID_INSERT_HOLE_DIA = SUPPORT_POLE_INSERT_DIA
LID_INSERT_DEPTH = SUPPORT_POLE_INSERT_DEPTH

# Bay -> box: 4 blind insert pockets in bay rear wall; screws through box back wall.
POWER_BANK_MOUNT_ENABLED = True
POWER_BANK_MOUNT_INSET_X = 1.20    # 12mm in from bay left/right edges
POWER_BANK_MOUNT_INSET_Z = 1.00    # 10mm in from bay bottom/top edges
POWER_BANK_INSERT_HOLE_DIA = _M3_BORE_CM
POWER_BANK_INSERT_DEPTH = _M3_BORE_DEPTH_CM
POWER_BANK_SCREW_CLEAR_DIA = INSERT_HARDWARE_M3_SCREW_CLEAR_DIA_MM / 10.0

# PicoCover -> BoxBaseLid: 4x screw holes in cover; 4x insert bores in main lid (no through-holes in lid)
PICO_COVER_INSERT_DIA = _M3_BORE_CM
PICO_COVER_INSERT_DEPTH = _M3_BORE_DEPTH_CM
PICO_COVER_SCREW_CLEAR_DIA = LID_SCREW_CLEAR_DIA
PICO_COVER_MOUNT_ALONG_FLANGE = 0.0  # 0 = flange mid; + moves toward cover center (cm)
PICO_COVER_SCREW_COUNTERSINK = LID_SCREW_COUNTERSINK
PICO_COVER_SCREW_COUNTERSINK_DIA = LID_SCREW_COUNTERSINK_DIA
PICO_COVER_SCREW_COUNTERSINK_DEPTH = LID_SCREW_COUNTERSINK_DEPTH

# --- VOLUME KNOB CUTOUT (side wall) ---
VOLUME_KNOB_ENABLED = False
VOLUME_KNOB_DIAMETER = 0.7    # 7mm diameter (fits 6mm shaft pot)
VOLUME_KNOB_Z_OFFSET = 0.3    # Height from floor
VOLUME_KNOB_Y_OFFSET = -2.0   # Position along wall (0 = center, negative = toward back)
VOLUME_KNOB_SIDE = 'RIGHT'

# --- SPEAKER CUTOUTS (front wall, left and right of center) ---
# 40mm square flange, 34mm body, 31mm deep, 4 corner screws
SPEAKERS_ENABLED = True
SPEAKER_FLANGE = 4.0          # 40mm square mounting flange
SPEAKER_BODY_DIA = 3.05       # ~30mm cone/surround + 0.5mm clearance
SPEAKER_DEPTH = 3.1           # 31mm behind the flange
SPEAKER_Z_OFFSET = 2.5        # Center height from floor
SPEAKER_EDGE_INSET = 4.8      # Center inset from the left/right ends (toward middle)
SPEAKER_SCREW_DIA = 0.22      # 2.2mm screw holes
SPEAKER_SCREW_SPACING = 3.2   # 32mm hole-to-hole (4mm in from each flange edge)
SPEAKER_RING_THICK = 0         # no inner lip — plain through-hole only
SPEAKER_RING_WIDTH = 0

# Rebuild traced logo meshes this run (slow image trace).
# False = skip all logo art so the box/lid iterate faster.
# Rollback baseline (BoxBase OK, no logos): see CHECKPOINT_BOXBASE_OK.md
BUILD_LOGOS = True
# Engraved icons on printed parts (unicorn, rainbow keys, Pico cover, power-bank door).
ICON_DISPLAY = True

# --- UNICORN (front wall) ---
UNICORN_ENABLED = True
UNICORN_IMAGE = os.path.join(
    PROJECT_DIR, "old", "model", "ChatGPT Image Aug 21, 2026, 08_15_43 PM.png")
UNICORN_WIDTH = 2.8           # 28mm
UNICORN_DEPTH = 0.1           # 1mm plaque thickness (separate object)
UNICORN_MARGIN_Z = 0.3        # 3mm from floor/top

# --- RAINBOW KEYS (lid, other side of the keypad, mirrored) ---
RAINBOW_KEYS_ENABLED = True
RAINBOW_KEYS_IMAGE = os.path.join(
    PROJECT_DIR, "old", "model", "ChatGPT Image Aug 22, 2026, 06_52_01 PM.png")
RAINBOW_KEYS_WIDTH = None     # None = largest size that fits beside the keypad
RAINBOW_KEYS_GAP = 0.25       # 2.5mm gap from the keypad grid and Pico bump
RAINBOW_KEYS_EDGE = 0.30      # 3mm keepout from the lid edge
ENGRAVE_MAX_DIM = 960         # trace resolution (px)
ENGRAVE_RDP_PX = 0.25         # pixel-space simplify
ENGRAVE_MAX_PTS = 1200        # keep enough outline points
ENGRAVE_MIN_FEATURE = 0.008   # 0.08mm world-space simplify
ENGRAVE_MIN_ISLAND = 3        # keep the tiny horn-tip dot
ENGRAVE_DUST = 4              # fill only 4-pixel specks, keep real holes
ENGRAVE_MIN_STRUCT = 0.12     # 1.2mm — drop specks on large art (both bbox dims)
ENGRAVE_MIN_STRUCT_TEXT = 0.05  # 0.5mm — text logos (keeps thin strokes + tittle dots)
ENGRAVE_TEXT_MIN_ISLAND = 2   # trace pixels — keep small “i” dots in text art
# "plaque" = separate glue-on parts; "engrave" = recessed into BoxBase / lids.
LOGO_MODE = "engrave"
LOGO_ENGRAVE_DEPTH_MM = 0.45  # power-bank charging icon, Unicorn on base, Rainbow Keys on lid
LOGO_ENGRAVE_OVERLAP_MM = 0.12   # past the outer face so the boolean seals
LOGO_ENGRAVE_DEPTH = LOGO_ENGRAVE_DEPTH_MM / 10.0
LOGO_ENGRAVE_OVERLAP = LOGO_ENGRAVE_OVERLAP_MM / 10.0
# Lid-only; power bank / base logos stay at LOGO_ENGRAVE_DEPTH_MM (0.45 mm).
RAINBOW_KEYS_ENGRAVE_DEPTH_MM = 0.65
# Thin rectangle under each logo plaque (plaque mode only).
LOGO_BACKING_ENABLED = True
LOGO_BACKING_THICK_MM = 0.25   # 0.25 mm backing sheet (below the raised art)
LOGO_BACKING_MARGIN_MM = 0.6   # pad around art bounding box
LOGO_BACKING_THICK = LOGO_BACKING_THICK_MM / 10.0
LOGO_BACKING_MARGIN = LOGO_BACKING_MARGIN_MM / 10.0

# --- PICO COVER LOGO (top of PicoCover) ---
PICO_COVER_LOGO_ENABLED = False
PICO_COVER_LOGO_IMAGE = os.path.join(
    PROJECT_DIR, "old", "model", "ChatGPT Image Aug 21, 2026, 08_17_46 PM.png")
PICO_COVER_LOGO_WIDTH = None   # None = largest size that fits on the cover top
PICO_COVER_LOGO_DEPTH = 0.1    # 1mm plaque thickness (separate object)
PICO_COVER_LOGO_MARGIN = 0.20  # 2mm inset from the cover edges
PICO_COVER_LOGO_ENGRAVE_DEPTH_MM = 0.80

# --- POWER BANK LID LOGO (charging icon on the back door) ---
POWER_BANK_LOGO_ENABLED = True
POWER_BANK_LOGO_IMAGE = os.path.join(
    PROJECT_DIR, "old", "model", "ChatGPT Image Aug 24, 2026, 08_27_27 PM.png")
POWER_BANK_LOGO_WIDTH = 4.20   # 42mm, centered on the door
POWER_BANK_LOGO_DEPTH = 0.10   # 1mm plaque
POWER_BANK_LOGO_MARGIN = 0.80  # 8mm inset from the door edges

if not BUILD_LOGOS:
    UNICORN_ENABLED = False
    RAINBOW_KEYS_ENABLED = False
    PICO_COVER_LOGO_ENABLED = False
    POWER_BANK_LOGO_ENABLED = False

if not ICON_DISPLAY:
    UNICORN_ENABLED = False
    RAINBOW_KEYS_ENABLED = False
    PICO_COVER_LOGO_ENABLED = False
    POWER_BANK_LOGO_ENABLED = False

# --- RGB KEYPAD BASE + WALL-MOUNT M3 LEDGES ---
KEYPAD_STANDOFFS_ENABLED = True
KEYPAD_LEDGE_PRINT_SEPARATE = True   # True = WallLedges STL + glue guides on BoxBase
KEYPAD_LEDGE_GLUE_MARKS = True       # shallow pockets + dark paint on inner wall (PRINT_SEPARATE)
KEYPAD_LEDGE_GLUE_GUIDE_DEPTH = 0.08
KEYPAD_STANDOFF_HEIGHT = 8.9         # 89mm — top of ledge shelf / TopElecShelf floor
# M3 heat-set ledge geometry (same bore as INSERT_HARDWARE; converted to cm below)
M3_INSERT_HOLE_D_MM = INSERT_HARDWARE_M3_BORE_DIA_MM
M3_INSERT_DEPTH_MM = INSERT_HARDWARE_M3_BORE_DEPTH_MM
WALL_LEDGE_WIDTH_MM = 14.0
WALL_LEDGE_DEPTH_MM = 12.0
WALL_LEDGE_HEIGHT_MM = 9.0
WALL_LEDGE_CHAMFER_MM = 0.4
WALL_LEDGE_FILLET_MM = 0.5
WALL_LEDGE_GUSSET_DEPTH_MM = 6.0
WALL_LEDGE_MIN_FLOOR_MM = 2.5
WALL_LEDGE_WALL_OVERLAP_MM = 0.7   # bite into wall for a solid boolean union
M3_INSERT_HOLE_D = M3_INSERT_HOLE_D_MM / 10.0
M3_INSERT_DEPTH = M3_INSERT_DEPTH_MM / 10.0
WALL_LEDGE_WIDTH = WALL_LEDGE_WIDTH_MM / 10.0
WALL_LEDGE_DEPTH = WALL_LEDGE_DEPTH_MM / 10.0
WALL_LEDGE_HEIGHT = WALL_LEDGE_HEIGHT_MM / 10.0
WALL_LEDGE_CHAMFER = WALL_LEDGE_CHAMFER_MM / 10.0
WALL_LEDGE_FILLET = WALL_LEDGE_FILLET_MM / 10.0
WALL_LEDGE_GUSSET_DEPTH = WALL_LEDGE_GUSSET_DEPTH_MM / 10.0
WALL_LEDGE_MIN_FLOOR = WALL_LEDGE_MIN_FLOOR_MM / 10.0
WALL_LEDGE_WALL_OVERLAP = WALL_LEDGE_WALL_OVERLAP_MM / 10.0
KEYPAD_SHELF_SCREW_DIA = INSERT_HARDWARE_M3_SCREW_CLEAR_DIA_MM / 10.0
KEYPAD_BASE_ENABLED = True
KEYPAD_BASE_THICKNESS = 0.40      # 4mm plate, wall to wall
TOP_ELEC_SHELF_WIDTH = 12.0       # 120mm — wider top deck (keypad PCB is 101mm)
TOP_ELEC_SHELF_CABLE_SLOT_W = 0.65    # 6.5mm — small rect pass-through (shelf -X edge)
TOP_ELEC_SHELF_CABLE_SLOT_D = 1.00    # 10mm front-to-back
TOP_ELEC_SHELF_CABLE_SLOT_Y = 0.0      # vs pcb_center_y (+Y front)
ELEC_SHELF_ENABLED = True         # second shelf for VS1053 + SD reader
ELEC_SHELF_CLEARANCE = 3.00       # 30mm air under the keypad plate
ELEC_SHELF_THICKNESS = KEYPAD_BASE_THICKNESS
KEYPAD_MOUNT_X = 4.5              # 45mm from PCB center (reference)
KEYPAD_MOUNT_Y = 2.5              # 25mm from PCB center (reference)
KEYPAD_RAIL_HEIGHT = 0.14         # 1.4mm support rails under the long keypad edges
KEYPAD_RAIL_WIDTH = 0.32          # 3.2mm
ELEC_SHELF_CABLE_SLOT_ENABLED = False  # overlaps VS1053 header cutouts if True
CABLE_SLOT_W = 1.80               # 18mm (BottomElecShelf only, when enabled)
CABLE_SLOT_D = 4.00               # 40mm front-to-back

# VS1053 rear header through-cutouts on BottomElecShelf (measured on your module).
VS1053_HDR_LONG_LEN_MM = 44.0
VS1053_HDR_SHORT_LEN_MM = 36.0
VS1053_HDR_ROW_SPACING_MM = 46.5       # center-to-center between the two rows
VS1053_HDR_ROW_WIDTH_MM = 8.0          # row width across pins — measure if needed
VS1053_HDR_CLEARANCE_MM = 0.5          # extra on each side of each header box
VS1053_HDR_CENTER_X_MM = 14.0          # vs pcb_center_x (+X) — right on shelf for amp on left
VS1053_HDR_CENTER_Y_MM = 0.0           # pattern center vs pcb_center_y (+Y front)
VS1053_HDR_LENGTH_ALONG_X = True       # both cutouts parallel along shelf X
VS1053_HDR_LONG_ON_POS_Y = True        # 44 mm row on +Y side; 36 mm row on -Y

# Amp glue footprint on BottomElecShelf top (measured appearance size 37 x 21 x 13 mm).
AMP_GLUE_MARK_ENABLED = True
AMP_FOOTPRINT_X_MM = 37.0
AMP_FOOTPRINT_Y_MM = 21.0
AMP_GLUE_MARK_DEPTH_MM = 0.25
AMP_GLUE_LEFT_INSET_MM = 5.0           # from BottomElecShelf -X edge to amp footprint left edge
AMP_GLUE_CENTER_Y_MM = 0.0             # vs pcb_center_y (+Y front)
AMP_GLUE_MARK_PAINT = False            # dark viewport paint (pocket geometry remains)

# ============================================================
# SCRIPT
# ============================================================

for obj in bpy.data.objects:
    bpy.data.objects.remove(obj)
for mesh in bpy.data.meshes:
    bpy.data.meshes.remove(mesh)
_stale_poles = bpy.data.collections.get(SUPPORT_POLE_COLLECTION)
if _stale_poles is not None:
    bpy.data.collections.remove(_stale_poles)

engrave_paints = []
front_logo_jobs = []
FIT_WARNINGS = []
DECOR_FEATURE_SPANS = []
DECOR_SKIPPED_ISLANDS = 0
DECOR_SKIPPED_HOLES = 0
cover_bounds = None
pico = None
usb_z = None
lid_rib_boxes = []
lid_mount_sites = []
lid_snap_sites = []
pb_gusset_boxes = []
pb_cable_box = None
pb_door_y = None
pb_opening_y = None
cover_usb_box = None
keypad_rail_boxes = []

def _warn(msg):
    FIT_WARNINGS.append(msg)
    print(f"WARNING: {msg}")


def _xy_overlap(a, b):
    """Axis-aligned XY overlap. Each box is (xmin, xmax, ymin, ymax)."""
    return not (a[1] < b[0] or a[0] > b[1] or a[3] < b[2] or a[2] > b[3])

if not ICON_DISPLAY:
    print("LOGOS: skipped (ICON_DISPLAY = False)")
elif not BUILD_LOGOS:
    print("LOGOS: skipped (set BUILD_LOGOS = True to rebuild)")
elif LOGO_MODE == "plaque":
    print("LOGOS: separate plaque STLs (LOGO_MODE = 'plaque')")
else:
    print(f"LOGOS: engraved into parts — {LOGO_ENGRAVE_DEPTH_MM:.2f} mm deep "
          f"(LOGO_MODE = 'engrave')")

def _mm_to_scene(mm):
    """Millimeters to this file's centimeter scene units."""
    return mm / 10.0


def _rgb_axis_mm(count, pitch_mm):
    """Center offsets along one axis. 4 x 15 mm -> -22.5, -7.5, 7.5, 22.5."""
    mid = (count - 1) / 2.0
    return [(i - mid) * pitch_mm for i in range(count)]


def _verify_rgb_keypad_spec():
    """Fail the build if the keypad numbers drift from the paper template."""
    axis = _rgb_axis_mm(COLUMNS, PITCH)
    expected = [-22.5, -7.5, 7.5, 22.5]
    if ROWS != 4 or COLUMNS != 4:
        raise RuntimeError(f"RGB grid must be 4x4, got {ROWS}x{COLUMNS}")
    if axis != expected or _rgb_axis_mm(ROWS, PITCH) != expected:
        raise RuntimeError(f"RGB centers {axis} != {expected}")
    if abs((PITCH - BUTTON_SIZE) - 5.0) > 1e-9:
        raise RuntimeError("edge-to-edge button gap must be 5 mm")
    if abs((OPENING_SIZE - BUTTON_SIZE) / 2.0 - 0.3) > 1e-9:
        raise RuntimeError("opening clearance must be 0.3 mm per side")
    button_span = (COLUMNS - 1) * PITCH + BUTTON_SIZE
    opening_span = (COLUMNS - 1) * PITCH + OPENING_SIZE
    if abs(button_span - 55.0) > 1e-9 or abs(opening_span - 55.6) > 1e-9:
        raise RuntimeError(
            f"grid span buttons {button_span} mm, openings {opening_span} mm")
    return axis


_RGB_AXIS_MM = _verify_rgb_keypad_spec()

# Calculate grid center. Placement uses the 55 mm button grid, not the
# slightly larger clearance openings, so the keypad stays on its lid position.
LID_LEFT_EDGE = -BOX_LENGTH / 2
GRID_HOLE_SIZE = _mm_to_scene(OPENING_SIZE)
spacing = _mm_to_scene(PITCH)
grid_total_width = _mm_to_scene((COLUMNS - 1) * PITCH + BUTTON_SIZE)
if GRID_ON_RIGHT:
    # 180° flip: pads toward the screen, Pico on the outer end
    GRID_CENTER_X = (BOX_LENGTH / 2 - GRID_EDGE_MARGIN - grid_total_width / 2
                     - 5.0 + GRID_CENTER_SHIFT)
    PICO_GRID_OFFSET = 5.0
    BUTTON_OFFSET_X = -2.5
else:
    GRID_CENTER_X = LID_LEFT_EDGE + GRID_EDGE_MARGIN + grid_total_width / 2
    PICO_GRID_OFFSET = 5.0
    BUTTON_OFFSET_X = -2.5
GRID_CENTER_Y = 0
_auto_grid_center = GRID_CENTER is None
if not _auto_grid_center:
    GRID_CENTER_X = _mm_to_scene(GRID_CENTER[0])
    GRID_CENTER_Y = _mm_to_scene(GRID_CENTER[1])
else:
    GRID_CENTER = (GRID_CENTER_X * 10.0, GRID_CENTER_Y * 10.0)

# The OLED stays on the lid, to the left of the keys.
# Slide the keypad grid, Pico cover, and the shelf under them toward +X.
KEYPAD_FROM_OLED_SHIFT = 1.35  # 13.5 mm; OLED_PAD_GAP keeps the screen clear of the keys
if _auto_grid_center:
    GRID_CENTER_X += KEYPAD_FROM_OLED_SHIFT
    GRID_CENTER = (GRID_CENTER_X * 10.0, GRID_CENTER_Y * 10.0)
    print(f"KEYPAD: shifted {KEYPAD_FROM_OLED_SHIFT*10:.1f} mm away from the OLED, "
          f"still on the {TOP_ELEC_SHELF_WIDTH*10:.0f} mm electronics shelf")

# Pico placement: plugged into the socket headers on top of the keypad PCB
KEYPAD_PCB_TOP_Z = BOX_FLOOR + KEYPAD_STANDOFF_HEIGHT + PCB_THICKNESS
PICO_CENTER_X = GRID_CENTER_X + PICO_GRID_OFFSET
PICO_CENTER_Y = 0
PICO_PCB_BOTTOM_Z = KEYPAD_PCB_TOP_Z + HEADER_HEIGHT
PICO_PCB_TOP_Z = PICO_PCB_BOTTOM_Z + PICO_PCB_THICKNESS

# === BOX BASE ===
inner_x = BOX_LENGTH / 2 - BOX_WALL
inner_y = BOX_WIDTH / 2 - BOX_WALL
lid_snap_corners = ((1, 1), (1, -1), (-1, 1), (-1, -1))

bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, BOX_HEIGHT/2))
box = bpy.context.object
box.dimensions = (BOX_LENGTH, BOX_WIDTH, BOX_HEIGHT)
bpy.ops.object.transform_apply(scale=True)

# Through outer top (z=BOX_HEIGHT); wall rim comes from XY inset, not a solid inner lid.
_box_cavity_h = BOX_HEIGHT - BOX_FLOOR
bpy.ops.mesh.primitive_cube_add(
    size=2, location=(0, 0, BOX_FLOOR + _box_cavity_h / 2))
inner = bpy.context.object
inner.dimensions = (
    BOX_LENGTH - 2 * BOX_WALL, BOX_WIDTH - 2 * BOX_WALL, _box_cavity_h)
bpy.ops.object.transform_apply(scale=True)

box.modifiers.new("Hollow", 'BOOLEAN').operation = 'DIFFERENCE'
box.modifiers["Hollow"].object = inner
box.modifiers["Hollow"].solver = 'EXACT'
bpy.context.view_layer.objects.active = box
bpy.ops.object.modifier_apply(modifier="Hollow")
bpy.data.objects.remove(inner)
box.name = "BoxBase"

if BOX_CORNER_RADIUS > 0:
    bevel = box.modifiers.new("Bevel", 'BEVEL')
    bevel.width = BOX_CORNER_RADIUS
    bevel.segments = 8
    bevel.limit_method = 'ANGLE'
    bevel.angle_limit = 1.0472  # 60 degrees
    bpy.ops.object.modifier_apply(modifier="Bevel")

# === UNICORN ENGRAVING (back wall) ===
def _rdp(points, eps):
    stack = [(0, len(points) - 1)]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    while stack:
        start, end = stack.pop()
        ax, ay = points[start]
        bx, by = points[end]
        dx, dy = bx - ax, by - ay
        den = math.hypot(dx, dy) or 1.0
        maxd = -1.0
        idx = start
        for i in range(start + 1, end):
            px, py = points[i]
            d = abs(dy * px - dx * py + bx * ay - by * ax) / den
            if d > maxd:
                maxd = d
                idx = i
        if maxd > eps:
            keep[idx] = True
            stack.append((start, idx))
            stack.append((idx, end))
    return [p for p, k in zip(points, keep) if k]


def _trace_boundary(inside, start, max_pts=ENGRAVE_MAX_PTS):
    """Walk only boundary pixels so the path cannot cut through the shape."""
    dirs = [(1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1)]

    def is_bound(x, y):
        if not inside(x, y):
            return False
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if not inside(x + dx, y + dy):
                return True
        return False

    x, y = start
    if not is_bound(x, y):
        found = False
        for dx, dy in dirs:
            if is_bound(x + dx, y + dy):
                x, y = x + dx, y + dy
                found = True
                break
        if not found:
            return []

    contour = []
    bx, by = x - 1, y
    first = (x, y)
    for _ in range(40000):
        contour.append((x + 0.5, y + 0.5))
        try:
            bidx = dirs.index((bx - x, by - y))
        except ValueError:
            bidx = 4
        found = False
        for k in range(1, 9):
            i = (bidx + k) % 8
            nx, ny = x + dirs[i][0], y + dirs[i][1]
            if is_bound(nx, ny):
                pi = (i - 1) % 8
                bx, by = x + dirs[pi][0], y + dirs[pi][1]
                x, y = nx, ny
                found = True
                break
        if not found:
            break
        if (x, y) == first and len(contour) > 32:
            break
    if len(contour) < 8:
        return []
    if contour[0] == contour[-1]:
        contour = contour[:-1]
    simplified = _rdp(contour, ENGRAVE_RDP_PX)
    eps = ENGRAVE_RDP_PX
    while len(simplified) > max_pts and eps < 1.2:
        eps += 0.08
        simplified = _rdp(contour, eps)
    return simplified


def _silhouette_islands(image_path, max_dim=None, min_island=None):
    """Black islands plus enclosed white holes (letters, eye, mane cuts)."""
    max_dim = max_dim or ENGRAVE_MAX_DIM
    min_island = ENGRAVE_MIN_ISLAND if min_island is None else min_island
    img = bpy.data.images.load(image_path)
    w, h = img.size
    pixels = [0.0] * (w * h * 4)
    img.pixels.foreach_get(pixels)
    bpy.data.images.remove(img)

    pad = 3
    nw0 = max(12, int(w * min(1.0, max_dim / max(w, h))))
    nh0 = max(12, int(h * min(1.0, max_dim / max(w, h))))
    nw, nh = nw0 + 2 * pad, nh0 + 2 * pad
    raw = [False] * (nw0 * nh0)
    for y in range(nh0):
        sy = min(h - 1, int((y + 0.5) / nh0 * h))
        for x in range(nw0):
            sx = min(w - 1, int((x + 0.5) / nw0 * w))
            i = (sy * w + sx) * 4
            lum = 0.299 * pixels[i] + 0.587 * pixels[i + 1] + 0.114 * pixels[i + 2]
            raw[y * nw0 + x] = lum < 0.58
    # 1px dilate so the horn tip and spiral beads stay connected
    grown = list(raw)
    for y in range(nh0):
        for x in range(nw0):
            if raw[y * nw0 + x]:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < nw0 and 0 <= ny < nh0 and raw[ny * nw0 + nx]:
                    grown[y * nw0 + x] = True
                    break
    mask = [False] * (nw * nh)
    for y in range(nh0):
        for x in range(nw0):
            mask[(y + pad) * nw + (x + pad)] = grown[y * nw0 + x]

    def components(want_black):
        seen = [False] * (nw * nh)
        comps = []
        for i in range(nw * nh):
            if seen[i] or mask[i] != want_black:
                continue
            q = deque([i])
            seen[i] = True
            cells = []
            border = False
            while q:
                j = q.popleft()
                x, y = j % nw, j // nw
                cells.append((x, y))
                if x == 0 or y == 0 or x == nw - 1 or y == nh - 1:
                    border = True
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < nw and 0 <= ny < nh:
                        k = ny * nw + nx
                        if not seen[k] and mask[k] == want_black:
                            seen[k] = True
                            q.append(k)
            comps.append((cells, border))
        return comps

    for cells, border in components(False):
        if not border and len(cells) <= ENGRAVE_DUST:
            for x, y in cells:
                mask[y * nw + x] = True

    black_comps = []
    for cells, _border in components(True):
        if len(cells) >= min_island:
            black_comps.append(set(cells))

    owner = {}
    for i, cells in enumerate(black_comps):
        for c in cells:
            owner[c] = i

    holes_by = [[] for _ in black_comps]
    for cells, border in components(False):
        if border or len(cells) < 6:
            continue
        parent = None
        for x, y in cells:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nxy = (x + dx, y + dy)
                if nxy in owner:
                    parent = owner[nxy]
                    break
            if parent is not None:
                break
        if parent is None:
            continue
        hole_set = set(cells)
        start = min(cells, key=lambda c: (c[1], c[0]))
        contour = _trace_boundary(lambda x, y: (x, y) in hole_set, start)
        if len(contour) >= 6:
            holes_by[parent].append(contour)

    islands = []
    for i, cells in enumerate(black_comps):
        start = min(cells, key=lambda c: (c[1], c[0]))
        outer = _trace_boundary(lambda x, y: (x, y) in cells, start)
        if len(outer) >= 8:
            islands.append((outer, holes_by[i]))
    return islands


def _join_objects(parts, name):
    if not parts:
        return None
    bpy.ops.object.select_all(action='DESELECT')
    for part in parts:
        part.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    if len(parts) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = name
    return obj


def _bbox_wh(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return max(xs) - min(xs), max(ys) - min(ys)


def _span_xy(pts):
    w, h = _bbox_wh(pts)
    return min(w, h)


def _is_tiny_feature(pts, min_struct):
    """Drop only specks where BOTH bbox dimensions are below min_struct.
    Thin letter strokes (e.g. 'i') have one large dimension and are kept."""
    w, h = _bbox_wh(pts)
    return w < min_struct and h < min_struct


def _build_plaque(islands, mapper, thick, name, min_struct=None, include_backing=None,
                  join=True):
    global DECOR_SKIPPED_ISLANDS, DECOR_SKIPPED_HOLES
    min_struct = ENGRAVE_MIN_STRUCT if min_struct is None else min_struct
    if include_backing is None:
        include_backing = LOGO_BACKING_ENABLED and _logo_plaque_mode()
    parts = []
    n_pts = 0
    n_holes = 0
    skipped_here = 0
    bb_min_x = bb_min_y = float("inf")
    bb_max_x = bb_max_y = float("-inf")

    def _grow_bbox(pts):
        nonlocal bb_min_x, bb_min_y, bb_max_x, bb_max_y
        for x, y in pts:
            bb_min_x = min(bb_min_x, x)
            bb_max_x = max(bb_max_x, x)
            bb_min_y = min(bb_min_y, y)
            bb_max_y = max(bb_max_y, y)

    for i, (outer, holes) in enumerate(islands):
        opts = _rdp([mapper(x, y) for x, y in outer], ENGRAVE_MIN_FEATURE)
        if len(opts) < 8:
            continue
        if _is_tiny_feature(opts, min_struct):
            DECOR_SKIPPED_ISLANDS += 1
            skipped_here += 1
            continue
        _grow_bbox(opts)
        DECOR_FEATURE_SPANS.append(_span_xy(opts))
        n_pts += len(opts)
        part = _prism_object(opts, thick, f"{name}_{i}")
        for j, hole in enumerate(holes):
            hpts = _rdp([mapper(x, y) for x, y in hole], ENGRAVE_MIN_FEATURE)
            if len(hpts) < 6:
                continue
            if _is_tiny_feature(hpts, min_struct):
                DECOR_SKIPPED_HOLES += 1
                skipped_here += 1
                continue
            _grow_bbox(hpts)
            DECOR_FEATURE_SPANS.append(_span_xy(hpts))
            n_pts += len(hpts)
            n_holes += 1
            cutter = _prism_object(hpts, thick + 0.1, f"{name}_h{i}_{j}")
            _boolean_cut(part, cutter, f"{name}H{i}_{j}", solver='MANIFOLD')
            mesh = cutter.data
            bpy.data.objects.remove(cutter, do_unlink=True)
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
        parts.append(part)
    if skipped_here:
        _warn(f"decorative feature below minimum recommended width "
              f"({name}: {skipped_here} island(s)/hole(s) under "
              f"{min_struct*10:.1f}mm skipped)")
    if include_backing and parts and bb_min_x < float("inf"):
        pad = LOGO_BACKING_MARGIN
        bw = (bb_max_x - bb_min_x) + 2 * pad
        bh = (bb_max_y - bb_min_y) + 2 * pad
        bcx = (bb_min_x + bb_max_x) / 2
        bcy = (bb_min_y + bb_max_y) / 2
        bt = LOGO_BACKING_THICK
        bpy.ops.mesh.primitive_cube_add(
            size=2,
            location=(bcx, bcy, -thick / 2 - bt / 2),
            rotation=(0.0, 0.0, 0.0))
        backing = bpy.context.object
        backing.name = f"{name}Backing"
        backing.dimensions = (bw, bh, bt)
        _apply_transform(backing)
        parts.insert(0, backing)
    if not parts:
        return None, n_pts, n_holes, 0
    if join:
        return _join_objects(parts, name), n_pts, n_holes, len(parts)
    return parts, n_pts, n_holes, len(parts)


def _prism_object(pts, thick, name):
    n = len(pts)
    verts = [(p[0], p[1], -thick / 2) for p in pts]
    verts += [(p[0], p[1], thick / 2) for p in pts]
    faces = [list(range(n - 1, -1, -1)), list(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, j + n, i + n])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _assign_engrave_color(obj):
    mat = bpy.data.materials.get("EnclosureBody")
    if mat is None:
        mat = bpy.data.materials.new("EnclosureBody")
        mat.diffuse_color = (0.62, 0.62, 0.62, 1)
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def _logo_glue_offset():
    return LOGO_BACKING_THICK if LOGO_BACKING_ENABLED else 0.0


def _logo_plaque_mode():
    return LOGO_MODE == "plaque"


def _logo_cut_thickness(plaque_depth):
    if _logo_plaque_mode():
        return plaque_depth
    return LOGO_ENGRAVE_DEPTH + LOGO_ENGRAVE_OVERLAP


def _logo_plaque_depth(plaque_depth):
    return plaque_depth if _logo_plaque_mode() else LOGO_ENGRAVE_DEPTH


def _purge_standalone_logo(name):
    ob = bpy.data.objects.get(name)
    if ob is not None:
        _remove_mesh_object(ob)


def _object_world_aabb(obj):
    pts = [obj.matrix_world @ v.co for v in obj.data.vertices]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def _y_face_cutter_center_y(face_y, depth, inward_increasing_y):
    """Position a -pi/2 X-rotated prism cutter on a Y-normal wall face."""
    thick = depth + LOGO_ENGRAVE_OVERLAP
    ov = LOGO_ENGRAVE_OVERLAP
    if inward_increasing_y:
        return face_y - ov + thick / 2
    return face_y + ov - thick / 2


def _z_top_cutter_center_z(face_z, depth):
    thick = depth + LOGO_ENGRAVE_OVERLAP
    return face_z + LOGO_ENGRAVE_OVERLAP - thick / 2


def _engrave_cutter_into(target, cutter, tag, paint_target=None, solver='EXACT',
                         cleanup=True):
    if cutter is None:
        return False
    aabb = _object_world_aabb(cutter)
    _boolean_cut(target, cutter, tag, solver=solver)
    _remove_mesh_object(cutter)
    if paint_target:
        engrave_paints.append((paint_target, aabb))
    if cleanup:
        _mesh_cleanup_after_boolean(target)
    return True


def _orient_front_wall_cutter(obj, z_center, depth):
    obj.rotation_euler[0] = -math.pi / 2
    obj.location = (
        0.0,
        _y_face_cutter_center_y(BOX_WIDTH / 2, depth, inward_increasing_y=False),
        z_center)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    obj.select_set(False)


def _engrave_parts_into(target, parts, tag, cleanup=True, solver='MANIFOLD'):
    if not parts:
        return False
    for i, part in enumerate(parts):
        _boolean_cut(target, part, f"{tag}{i}", solver=solver)
        _remove_mesh_object(part)
    if cleanup:
        _mesh_cleanup_after_boolean(target)
        # Do not run _remove_faces_with_long_edges on engraved shells — it strips
        # BoxBase front-wall quads (179 mm edges are normal box corners).
    return True


def _add_engrave_materials(obj):
    if not obj.data.materials:
        body = bpy.data.materials.new(f"{obj.name}_Body")
        body.diffuse_color = (0.62, 0.62, 0.62, 1)
        obj.data.materials.append(body)
    name = f"{obj.name}_Engrave"
    if name not in [m.name for m in obj.data.materials if m]:
        eng = bpy.data.materials.new(name)
        eng.diffuse_color = (0.02, 0.02, 0.02, 1)
        obj.data.materials.append(eng)
    return len(obj.data.materials) - 1


def _paint_aabb(obj, mat_idx, xmin, xmax, ymin, ymax, zmin, zmax):
    obj.data.update()
    n = 0
    for poly in obj.data.polygons:
        c = obj.matrix_world @ poly.center
        if xmin <= c.x <= xmax and ymin <= c.y <= ymax and zmin <= c.z <= zmax:
            poly.material_index = mat_idx
            n += 1
    return n


def _boolean_cut(target, cutter, name, solver='EXACT'):
    v0 = len(target.data.vertices)
    backup = target.data.copy()
    bpy.context.view_layer.objects.active = target
    mod = target.modifiers.new(name, 'BOOLEAN')
    mod.operation = 'DIFFERENCE'
    mod.object = cutter
    mod.solver = solver
    bpy.ops.object.modifier_apply(modifier=name)
    v1 = len(target.data.vertices)
    min_ok = max(12, int(v0 * 0.15))
    if v1 < min_ok:
        print(f"{name} boolean emptied the mesh ({v0} -> {v1}), reverting, trying MANIFOLD")
        old = target.data
        target.data = backup
        if old.users == 0:
            bpy.data.meshes.remove(old)
        if solver != 'MANIFOLD':
            return _boolean_cut(target, cutter, name + "M", solver='MANIFOLD')
        print(f"{name} MANIFOLD also failed")
        return 0
    if backup.users == 0:
        bpy.data.meshes.remove(backup)
    print(f"{name} boolean verts {v0} -> {v1} ({v1-v0:+d})")
    return v1 - v0


def _apply_transform(obj):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    obj.select_set(False)


def _parent_keep(child, parent):
    child.parent = parent
    child.matrix_parent_inverse = parent.matrix_world.inverted()


def _mesh_from_profile(name, profile_xz, depth_y):
    """Closed (x, z) profile extruded along Y. FDM-friendly solid."""
    bm = bmesh.new()
    half = depth_y / 2
    front = [bm.verts.new((x, -half, z)) for x, z in profile_xz]
    back = [bm.verts.new((x, half, z)) for x, z in profile_xz]
    bm.verts.ensure_lookup_table()
    n = len(profile_xz)
    if n >= 3:
        bm.faces.new(list(reversed(front)))
        bm.faces.new(back)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((front[i], front[j], back[j], back[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _make_snap_tab(name, thickness=None, length=None, width=None, root_fillet=None):
    """Cantilever hook: 45° lead-in and 45° catch, prints hook-down without supports."""
    t = SNAP_TAB_THICKNESS if thickness is None else thickness
    h = SNAP_HOOK_DEPTH
    L = SNAP_TAB_LENGTH if length is None else length
    ov = SNAP_TAB_OVERLAP
    lead = SNAP_LEAD_IN
    eng = SNAP_ENGAGE_DEPTH
    rf = SNAP_TAB_ROOT_FILLET if root_fillet is None else root_fillet
    w = SNAP_TAB_WIDTH if width is None else width
    root = LID_BUMP_WALL + 0.05
    profile = [
        (-t, 0.0),
        (-t, L + ov),
        (root, L + ov),
        (root, L),
        (rf, L),
        (0.0, L - rf),
        (0.0, lead + eng + h),
        (h, lead + eng),
        (h, lead),
        (0.0, 0.0),
    ]
    return _mesh_from_profile(name, profile, w)


def _make_snap_receiver(name, clearance):
    """Catch ledge on the lid hole: 45° lead-in on top, shelf underneath."""
    h = SNAP_HOOK_DEPTH + clearance
    lip = 0.14
    lead = SNAP_LEAD_IN
    shelf = SNAP_ENGAGE_DEPTH + clearance
    # Local: hole at x<0, lid at x>0, z=0 at the bottom of the lead-in.
    profile = [
        (-0.02, lead),
        (-0.02, lead + shelf + lead),
        (h + lip, lead + shelf + lead),
        (h + lip, 0.0),
        (h, 0.0),
        (0.0, lead),
    ]
    return _mesh_from_profile(name, profile, SNAP_TAB_WIDTH + 2 * clearance)


def _place_on_pico_wall(obj, side, y, z_bottom, inner_min_x, inner_max_x):
    """Canonical hook points +X. LEFT wall rotates 180° so the hook goes into the lid."""
    if side == "RIGHT":
        obj.location = (inner_max_x, y, z_bottom)
        obj.rotation_euler = (0.0, 0.0, 0.0)
    else:
        obj.location = (inner_min_x, y, z_bottom)
        obj.rotation_euler = (0.0, 0.0, math.pi)
    _apply_transform(obj)


def _place_on_y_wall(obj, side, x, z_bottom, inner_min_y, inner_max_y):
    """Hook points +X in local space. FRONT/BACK rotate so it bites the wall rib."""
    if side == "FRONT":
        obj.location = (x, inner_max_y, z_bottom)
        obj.rotation_euler = (0.0, 0.0, math.pi / 2)
    else:
        obj.location = (x, inner_min_y, z_bottom)
        obj.rotation_euler = (0.0, 0.0, -math.pi / 2)
    _apply_transform(obj)


def _boolean_union(target, other, name, solver='EXACT'):
    bpy.context.view_layer.objects.active = target
    mod = target.modifiers.new(name, 'BOOLEAN')
    mod.operation = 'UNION'
    mod.object = other
    mod.solver = solver
    bpy.ops.object.modifier_apply(modifier=name)


_CORNER_POST_ORDER = (
    (-1, 1),
    (1, 1),
    (-1, -1),
    (1, -1),
)


def _purge_legacy_support_pole_objects():
    for ob in list(bpy.data.objects):
        if ob.name.startswith("Support_Pole") or ob.name.endswith("_Fuse"):
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me and getattr(me, "users", 0) == 0:
                bpy.data.meshes.remove(me)
    coll = bpy.data.collections.get(SUPPORT_POLE_COLLECTION)
    if coll is not None:
        bpy.data.collections.remove(coll)


def _support_pole_plan_center(sx, sy, post_w, post_d, inner_x, inner_y):
    """Boss inside the cavity corner (avoids thin wall-laminate slivers on boolean union)."""
    cx = sx * (inner_x - post_w / 2)
    cy = sy * (inner_y - post_d / 2)
    return cx, cy


def _mesh_remove_doubles(obj, threshold=0.00012):
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.remove_doubles(threshold=threshold)
    bpy.ops.object.mode_set(mode='OBJECT')


def _mesh_normals_out(obj):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.select_set(False)


def _mesh_cleanup_after_boolean(obj):
    _mesh_remove_doubles(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.delete_loose(use_verts=True, use_edges=True, use_faces=True)
    try:
        bpy.ops.mesh.dissolve_degenerate(threshold=0.0001)
    except TypeError:
        pass
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.select_set(False)
    _mesh_normals_out(obj)


def _mesh_max_edge_length(obj):
    me = obj.data
    if not me.edges:
        return 0.0
    verts = me.vertices
    best = 0.0
    for e in me.edges:
        a = obj.matrix_world @ verts[e.vertices[0]].co
        b = obj.matrix_world @ verts[e.vertices[1]].co
        best = max(best, (a - b).length)
    return best


def _remove_faces_with_long_edges(obj, min_long=10.0, aspect=6.0, max_face_area=None):
    """Drop boolean glitch slivers (one very long edge vs the others).

    When max_face_area is set (cm² in scene units), skip large faces so shell
    panels are not stripped after logo engraves on BoxBase.
    """
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bad = []
    for f in bm.faces:
        lengths = [e.calc_length() for e in f.edges]
        mx = max(lengths)
        mn = min(lengths)
        if mx > min_long and mn > 1e-6 and (mx / mn) > aspect:
            if max_face_area is not None and f.calc_area() > max_face_area:
                continue
            bad.append(f)
    if not bad:
        bm.free()
        return 0
    bmesh.ops.delete(bm, geom=bad, context='FACES')
    bm.to_mesh(obj.data)
    obj.data.update()
    bm.free()
    _mesh_remove_doubles(obj)
    _mesh_normals_out(obj)
    return len(bad)


def _mesh_simple_rounded_post(name, cx, cy, zc, width, depth, height):
    """Corner block with one bevel — simple rounded vertical post."""
    bpy.ops.mesh.primitive_cube_add(size=2, location=(cx, cy, zc))
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = (width, depth, height)
    _apply_transform(obj)
    r = min(
        POST_EXTERIOR_ROUND,
        width / 2 - 0.008,
        depth / 2 - 0.008)
    if r > 0.001:
        bpy.context.view_layer.objects.active = obj
        bevel = obj.modifiers.new("PostRound", 'BEVEL')
        bevel.width = r
        bevel.segments = max(2, int(POST_ROUND_SEGMENTS))
        bevel.limit_method = 'ANGLE'
        bevel.angle_limit = math.radians(55)
        try:
            bpy.ops.object.modifier_apply(modifier="PostRound")
        except RuntimeError:
            obj.modifiers.remove(bevel)
    return obj


def _remove_mesh_object(obj):
    if obj is None:
        return
    mesh = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if mesh is not None and mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def _rounded_rect_xy_loop(width, height, radius, segments=6):
    """Closed CCW loop in XY, centered at origin. width/height are full extents (scene cm)."""
    hw = width / 2
    hh = height / 2
    r = min(max(radius, 0.0), hw, hh)
    if r <= 1e-6:
        return [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    arc = max(int(segments), 2)
    corners = (
        (-hw + r, -hh + r, math.pi, 1.5 * math.pi),
        (hw - r, -hh + r, 1.5 * math.pi, 2.0 * math.pi),
        (hw - r, hh - r, 0.0, 0.5 * math.pi),
        (-hw + r, hh - r, 0.5 * math.pi, math.pi),
    )
    pts = []
    for cx, cy, a0, a1 in corners:
        # Both tangency endpoints are needed for exact extents and straight sides.
        for i in range(arc + 1):
            t = a0 + (a1 - a0) * (i / arc)
            point = (cx + r * math.cos(t), cy + r * math.sin(t))
            if not pts or math.dist(point, pts[-1]) > 1e-9:
                pts.append(point)
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) <= 1e-9:
        pts.pop()
    return pts


def _solid_rounded_rect(name, width, height, corner_r, thickness, segments=None):
    """Flat plate on XY: bottom at z=0, extruded +Z (scene cm)."""
    seg = BEZEL_CORNER_ARC_SEG if segments is None else segments
    loop = _rounded_rect_xy_loop(width, height, corner_r, seg)
    bm = bmesh.new()
    bottom = [bm.verts.new((x, y, 0.0)) for x, y in loop]
    top = [bm.verts.new((x, y, thickness)) for x, y in loop]
    bm.verts.ensure_lookup_table()
    n = len(loop)
    if n >= 3:
        bm.faces.new(list(reversed(bottom)))
        bm.faces.new(top)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((bottom[i], bottom[j], top[j], top[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _bezel_loop_distance(x, y, loop):
    """Signed distance to the actual convex cutter/plate polygon; negative inside."""
    inside = True
    distance = float('inf')
    for i, (ax, ay) in enumerate(loop):
        bx, by = loop[(i + 1) % len(loop)]
        dx, dy = bx - ax, by - ay
        inside = inside and dx * (y - ay) - dy * (x - ax) >= -1e-9
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        distance = min(distance, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return -distance if inside else distance


def _oled_bezel_screw_sites():
    """Validate in mm before any mesh changes; never silently relocate existing screws."""
    inner_w = BEZEL_OUTER_W - LEFT_BORDER - RIGHT_BORDER
    inner_h = BEZEL_OUTER_H - TOP_BORDER - BOTTOM_BORDER
    dims = (BEZEL_OUTER_W, BEZEL_OUTER_H, BEZEL_THICKNESS, inner_w, inner_h,
            LEFT_BORDER, RIGHT_BORDER, TOP_BORDER, BOTTOM_BORDER, SCREW_HOLE_DIA)
    if any(not math.isfinite(v) or v <= 0 for v in dims):
        raise ValueError("OLED bezel dimensions and borders must be positive and finite")
    for radius, width, height in ((OUTER_CORNER_RADIUS, BEZEL_OUTER_W, BEZEL_OUTER_H),
                                  (INNER_CORNER_RADIUS, inner_w, inner_h)):
        if not math.isfinite(radius) or not 0 <= radius <= min(width, height) / 2:
            raise ValueError("OLED bezel corner radius exceeds its rectangle")
    if (not math.isfinite(BEZEL_MIN_INNER_WEB) or BEZEL_MIN_INNER_WEB < 1.5
            or not math.isfinite(BEZEL_MIN_OUTER_WEB) or BEZEL_MIN_OUTER_WEB <= 0):
        raise ValueError("OLED bezel requires >=1.5mm inner web and positive outer web")
    measured = (SCREW_X_SPACING, SCREW_Y_SPACING,
                SCREW_CENTER_X_OFFSET, SCREW_CENTER_Y_OFFSET)
    if any(value is None for value in measured):
        return []
    if not all(math.isfinite(v) for v in measured) or min(measured[:2]) <= 0:
        raise ValueError("OLED bezel screw spacings must be positive and offsets finite")
    if min(measured[:2]) <= SCREW_HOLE_DIA:
        raise ValueError("OLED bezel screw holes overlap each other")
    outer = _rounded_rect_xy_loop(BEZEL_OUTER_W, BEZEL_OUTER_H,
                                  OUTER_CORNER_RADIUS, BEZEL_CORNER_ARC_SEG)
    ix = (LEFT_BORDER - RIGHT_BORDER) / 2
    iy = (BOTTOM_BORDER - TOP_BORDER) / 2
    inner = [(x + ix, y + iy) for x, y in _rounded_rect_xy_loop(
        inner_w, inner_h, INNER_CORNER_RADIUS, BEZEL_CORNER_ARC_SEG)]
    sites = []
    for label, xs, ys in (("top-left", -1, 1), ("top-right", 1, 1),
                           ("bottom-left", -1, -1), ("bottom-right", 1, -1)):
        x = SCREW_CENTER_X_OFFSET + xs * SCREW_X_SPACING / 2
        y = SCREW_CENTER_Y_OFFSET + ys * SCREW_Y_SPACING / 2
        inner_web = _bezel_loop_distance(x, y, inner) - SCREW_HOLE_DIA / 2
        outer_web = -_bezel_loop_distance(x, y, outer) - SCREW_HOLE_DIA / 2
        if inner_web < BEZEL_MIN_INNER_WEB - 1e-6 or outer_web < BEZEL_MIN_OUTER_WEB - 1e-6:
            raise ValueError(
                f"OLED bezel {label}: inner web {inner_web:.2f}mm, outer web {outer_web:.2f}mm; "
                "adjust trim dimensions around the measured screws, not the screw positions")
        sites.append((x / 10.0, y / 10.0))
    return sites


def _build_oled_bezel(center_x, center_y, lid_top):
    """Separate FDM-friendly bezel; flat back on lid_top at the OLED board center (not fused into the lid)."""
    outer_w = BEZEL_OUTER_W / 10.0
    outer_h = BEZEL_OUTER_H / 10.0
    screw_sites = _oled_bezel_screw_sites()
    inner_w = (BEZEL_OUTER_W - LEFT_BORDER - RIGHT_BORDER) / 10.0
    inner_h = (BEZEL_OUTER_H - TOP_BORDER - BOTTOM_BORDER) / 10.0
    thick = BEZEL_THICKNESS / 10.0
    outer_r = OUTER_CORNER_RADIUS / 10.0
    inner_r = INNER_CORNER_RADIUS / 10.0
    screw_r = SCREW_HOLE_DIA / 20.0

    bezel = _solid_rounded_rect("OLED_Bezel", outer_w, outer_h, outer_r, thick)
    _mesh_normals_out(bezel)

    inner = _solid_rounded_rect("OLED_BezelInnerCut", inner_w, inner_h, inner_r, thick + 0.08)
    inner.location = ((LEFT_BORDER - RIGHT_BORDER) / 20.0,
                      (BOTTOM_BORDER - TOP_BORDER) / 20.0, -0.02)
    _apply_transform(inner)
    _boolean_cut(bezel, inner, "OLEDBezelWindow")
    _remove_mesh_object(inner)

    hole_z = thick / 2
    hole_depth = thick + 0.24
    for i, (ox, oy) in enumerate(screw_sites):
        bpy.ops.mesh.primitive_cylinder_add(
            radius=screw_r,
            depth=hole_depth,
            vertices=24,
            location=(ox, oy, hole_z))
        hole = bpy.context.object
        _apply_transform(hole)
        _boolean_cut(bezel, hole, f"OLEDBezelScrew{i}")
        _remove_mesh_object(hole)

    ox_mm, oy_mm = BEZEL_XY_OFFSET_MM
    place_x = center_x + ox_mm / 10.0
    place_y = center_y + oy_mm / 10.0
    bezel.location = (place_x, place_y, lid_top)
    _apply_transform(bezel)
    _mesh_cleanup_after_boolean(bezel)
    lid = bpy.data.objects.get("BoxBaseLid")
    if lid is not None:
        mw = bezel.matrix_world.copy()
        bezel.parent = lid
        bezel.matrix_world = mw
    material = bpy.data.materials.get("OLED_Bezel_Black")
    if material is None:
        material = bpy.data.materials.new("OLED_Bezel_Black")
    material.diffuse_color = BEZEL_COLOR
    bezel.data.materials.append(material)
    bezel.color = BEZEL_COLOR
    bezel["screw_clearances_valid"] = bool(screw_sites)
    bezel["screw_spacing_confirmed"] = BEZEL_SCREW_SPACING_CONFIRMED
    bezel["screw_layout_verified"] = bool(screw_sites) and BEZEL_MEASUREMENTS_CONFIRMED
    bezel["fabrication_status"] = (
        ("Confirmed measurements; screw edge-clearance checks passed"
         if BEZEL_MEASUREMENTS_CONFIRMED else
         ("Screw spacing confirmed; verify opening, pattern offsets and rough-cut coverage before printing"
          if BEZEL_SCREW_SPACING_CONFIRMED else
          "PHOTO ESTIMATE: verify screw centers and screen/button clearance before printing"))
        if screw_sites else "UNDRILLED PREVIEW: supply all four measured screw parameters before printing")
    print(
        f"OLED_Bezel: {BEZEL_OUTER_W:.1f} x {BEZEL_OUTER_H:.1f} x {BEZEL_THICKNESS:.1f} mm, "
        f"window {inner_w*10:.1f} x {inner_h*10:.1f} mm, "
        f"borders L/R/T/B {LEFT_BORDER}/{RIGHT_BORDER}/{TOP_BORDER}/{BOTTOM_BORDER} mm, "
        f"on lid at ({place_x*10:.1f}, {place_y*10:.1f}) mm — separate printable")
    print(f"OLED_Bezel: {bezel['fabrication_status']}")
    return bezel


def _post_bore_cylinder(target, tag, cx, cy, radius, depth, z_center):
    """Vertical blind bore (cylinder axis parallel to global Z)."""
    bpy.ops.mesh.primitive_cylinder_add(
        radius=radius,
        depth=depth + 0.02,
        vertices=32,
        location=(cx, cy, z_center),
        rotation=(0.0, 0.0, 0.0))
    cutter = bpy.context.object
    _apply_transform(cutter)
    _boolean_cut(target, cutter, tag, solver='EXACT')
    _remove_mesh_object(cutter)


def _bevel_mesh_edges(obj, width, name="Fillet"):
    if width <= 0:
        return
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bevel = obj.modifiers.new(name, 'BEVEL')
    bevel.width = width
    bevel.segments = 2
    bevel.limit_method = 'ANGLE'
    bevel.angle_limit = math.radians(50)
    try:
        bpy.ops.object.modifier_apply(modifier=name)
    except RuntimeError:
        obj.modifiers.remove(bevel)
    obj.select_set(False)


def _chamfer_hole_top(obj, cx, cy, z_top, hole_r, chamfer, tag):
    if chamfer <= 0:
        return
    bpy.ops.mesh.primitive_cone_add(
        vertices=32,
        radius1=hole_r + chamfer,
        radius2=hole_r,
        depth=chamfer + 0.01,
        location=(cx, cy, z_top - chamfer / 2))
    cone = bpy.context.object
    cone.rotation_euler[0] = math.pi
    _apply_transform(cone)
    _boolean_cut(obj, cone, tag)
    _remove_mesh_object(cone)


def _ledge_block_layout(side, along, z_top):
    """
    Axis-aligned ledge block (no object rotation).
    Top at z_top; width/depth swap by wall; depth runs inward from inner wall face.
    """
    side = side.upper()
    ov = WALL_LEDGE_WALL_OVERLAP
    z_bot = z_top - WALL_LEDGE_HEIGHT
    cz = z_bot + WALL_LEDGE_HEIGHT / 2
    if side == "FRONT":
        y_wall = inner_y
        y_lo = y_wall - WALL_LEDGE_DEPTH
        y_hi = y_wall + ov
        cx, cy = along, (y_lo + y_hi) / 2
        return cx, cy, cz, WALL_LEDGE_WIDTH, y_hi - y_lo, WALL_LEDGE_HEIGHT
    if side == "BACK":
        y_wall = -inner_y
        y_lo = y_wall - ov
        y_hi = y_wall + WALL_LEDGE_DEPTH
        cx, cy = along, (y_lo + y_hi) / 2
        return cx, cy, cz, WALL_LEDGE_WIDTH, y_hi - y_lo, WALL_LEDGE_HEIGHT
    if side == "LEFT":
        x_wall = -inner_x
        x_lo = x_wall - ov
        x_hi = x_wall + WALL_LEDGE_DEPTH
        cx, cy = (x_lo + x_hi) / 2, along
        return cx, cy, cz, x_hi - x_lo, WALL_LEDGE_WIDTH, WALL_LEDGE_HEIGHT
    if side == "RIGHT":
        x_wall = inner_x
        x_lo = x_wall - WALL_LEDGE_DEPTH
        x_hi = x_wall + ov
        cx, cy = (x_lo + x_hi) / 2, along
        return cx, cy, cz, x_hi - x_lo, WALL_LEDGE_WIDTH, WALL_LEDGE_HEIGHT
    raise ValueError(f"_ledge_block_layout: unknown side {side!r}")


def _ledge_hole_xy(side, along):
    cx, cy, _cz, _dx, _dy, _dz = _ledge_block_layout(side, along, 0.0)
    return cx, cy


def _make_ledge_gusset(name, side, along, z_bot, z_top):
    """Triangular rib under the ledge, attached to the inner wall face."""
    hw = WALL_LEDGE_WIDTH / 2
    gd = min(WALL_LEDGE_GUSSET_DEPTH, WALL_LEDGE_DEPTH * 0.55)
    bm = bmesh.new()
    side = side.upper()
    if side == "FRONT":
        y_wall = inner_y
        y_in = y_wall - gd
        cx = along
        a0 = bm.verts.new((cx - hw, y_wall, z_bot))
        a1 = bm.verts.new((cx + hw, y_wall, z_bot))
        b0 = bm.verts.new((cx - hw, y_wall, z_top))
        b1 = bm.verts.new((cx + hw, y_wall, z_top))
        c0 = bm.verts.new((cx - hw, y_in, z_bot))
        c1 = bm.verts.new((cx + hw, y_in, z_bot))
    elif side == "BACK":
        y_wall = -inner_y
        y_in = y_wall + gd
        cx = along
        a0 = bm.verts.new((cx - hw, y_wall, z_bot))
        a1 = bm.verts.new((cx + hw, y_wall, z_bot))
        b0 = bm.verts.new((cx - hw, y_wall, z_top))
        b1 = bm.verts.new((cx + hw, y_wall, z_top))
        c0 = bm.verts.new((cx - hw, y_in, z_bot))
        c1 = bm.verts.new((cx + hw, y_in, z_bot))
    elif side == "LEFT":
        x_wall = -inner_x
        x_in = x_wall + gd
        cy = along
        a0 = bm.verts.new((x_wall, cy - hw, z_bot))
        a1 = bm.verts.new((x_wall, cy + hw, z_bot))
        b0 = bm.verts.new((x_wall, cy - hw, z_top))
        b1 = bm.verts.new((x_wall, cy + hw, z_top))
        c0 = bm.verts.new((x_in, cy - hw, z_bot))
        c1 = bm.verts.new((x_in, cy + hw, z_bot))
    elif side == "RIGHT":
        x_wall = inner_x
        x_in = x_wall - gd
        cy = along
        a0 = bm.verts.new((x_wall, cy - hw, z_bot))
        a1 = bm.verts.new((x_wall, cy + hw, z_bot))
        b0 = bm.verts.new((x_wall, cy - hw, z_top))
        b1 = bm.verts.new((x_wall, cy + hw, z_top))
        c0 = bm.verts.new((x_in, cy - hw, z_bot))
        c1 = bm.verts.new((x_in, cy + hw, z_bot))
    else:
        raise ValueError(f"_make_ledge_gusset: unknown side {side!r}")
    bm.faces.new((a0, a1, b1, b0))
    bm.faces.new((a0, b0, c0))
    bm.faces.new((a1, c1, b1))
    bm.faces.new((b0, b1, c1, c0))
    bm.faces.new((a0, c0, c1, a1))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def add_wall_mount_ledge(wall, side, along, z_top, tag, rotation=0.0, fuse=True):
    """
    Rectangular wall ledge with blind vertical M3 insert bore from the top face only.
    No 3D rotation — only X/Y extent and placement depend on the wall.
    """
    if rotation:
        print(f"{tag}: rotation argument ignored (ledges stay axis-aligned)")
    side = side.upper()
    z_bot = z_top - WALL_LEDGE_HEIGHT
    cx, cy, cz, dx, dy, dz = _ledge_block_layout(side, along, z_top)
    hole_x, hole_y = cx, cy

    bpy.ops.mesh.primitive_cube_add(
        size=2, location=(cx, cy, cz), rotation=(0.0, 0.0, 0.0))
    ledge = bpy.context.object
    ledge.name = f"{tag}Block"
    ledge.dimensions = (dx, dy, dz)
    _apply_transform(ledge)

    gusset = _make_ledge_gusset(f"{tag}Gusset", side, along, z_bot, z_top)
    _boolean_union(ledge, gusset, f"{tag}GussetU")
    _remove_mesh_object(gusset)

    max_bore = WALL_LEDGE_HEIGHT - WALL_LEDGE_MIN_FLOOR
    bore_depth = min(M3_INSERT_DEPTH, max_bore)
    # Bore before edge fillet — EXACT solver can wipe small beveled ledges (e.g. Elec1).
    _post_bore_cylinder(
        ledge, f"{tag}Insert", hole_x, hole_y,
        M3_INSERT_HOLE_D / 2, bore_depth, z_top - bore_depth / 2)
    _chamfer_hole_top(
        ledge, hole_x, hole_y, z_top,
        M3_INSERT_HOLE_D / 2, WALL_LEDGE_CHAMFER, f"{tag}Chamfer")
    _bevel_mesh_edges(ledge, WALL_LEDGE_FILLET, f"{tag}Fillet")

    _mesh_remove_doubles(ledge)
    if fuse and wall is not None:
        _boolean_union(wall, ledge, f"{tag}Union")
        _remove_mesh_object(ledge)
        return wall
    return ledge


def _create_corner_posts_on_box(box, floor_z, rim_z, inner_x, inner_y):
    """Rounded corner posts live only on BoxBase — no loose Support_Pole_* objects."""
    post_top = rim_z - POST_TOP_BELOW_RIM
    post_h = POST_HEIGHT if POST_HEIGHT is not None else (post_top - floor_z)
    sites = []
    v0 = len(box.data.vertices)
    for i, (sx, sy) in enumerate(_CORNER_POST_ORDER, start=1):
        cx, cy = _support_pole_plan_center(
            sx, sy, POST_WIDTH, POST_DEPTH, inner_x, inner_y)
        zc = floor_z + post_h / 2
        tmp = _mesh_simple_rounded_post(
            f"_CornerPostTmp{i}", cx, cy, zc, POST_WIDTH, POST_DEPTH, post_h)
        _boolean_union(box, tmp, f"BoxCornerPost{i}")
        tmp_mesh = tmp.data
        bpy.data.objects.remove(tmp, do_unlink=True)
        if tmp_mesh.users == 0:
            bpy.data.meshes.remove(tmp_mesh)
        if SUPPORT_POLE_INSERT_DIA > 0 and SUPPORT_POLE_INSERT_DEPTH > 0:
            _post_bore_cylinder(
                box, f"BoxCornerInsert{i}", cx, cy,
                SUPPORT_POLE_INSERT_DIA / 2,
                SUPPORT_POLE_INSERT_DEPTH,
                post_top - SUPPORT_POLE_INSERT_DEPTH / 2)
        sites.append((cx, cy))
    _mesh_remove_doubles(box)
    v1 = len(box.data.vertices)
    print(f"BoxBase corner posts: +{v1 - v0} verts on {box.name} (4 inner corners)")
    _purge_legacy_support_pole_objects()
    return sites, post_h


def _cut_boxbaselid_screw_holes(lid, sites, lid_z, lid_top, screw_dia,
                                countersink, cs_dia, cs_depth):
    for i, (mx, my) in enumerate(sites, start=1):
        bpy.ops.mesh.primitive_cylinder_add(
            radius=screw_dia / 2, depth=LID_THICKNESS * 4, vertices=16, location=(mx, my, lid_z))
        hole = bpy.context.object
        _apply_transform(hole)
        _boolean_cut(lid, hole, f"BoxBaseLidScrew{i}")
        bpy.data.objects.remove(hole)
        if countersink:
            bpy.ops.mesh.primitive_cylinder_add(
                radius=cs_dia / 2, depth=cs_depth, vertices=16,
                location=(mx, my, lid_top - cs_depth / 2))
            cs = bpy.context.object
            _apply_transform(cs)
            _boolean_cut(lid, cs, f"BoxBaseLidCS{i}")
            bpy.data.objects.remove(cs)


def _pico_cover_mount_sites(inner_min_x, inner_max_x, inner_min_y, inner_max_y,
                            wall, along_flange=0.0):
    """Four corners on the solid lid flange around the Pico opening (insert + screw XY)."""
    m = wall / 2 + along_flange
    return (
        (inner_min_x - m, inner_min_y - m),
        (inner_min_x - m, inner_max_y + m),
        (inner_max_x + m, inner_max_y + m),
        (inner_max_x + m, inner_min_y - m),
    )


def _add_pico_lid_insert_pockets(lid, sites, lid_top, insert_dia, insert_depth):
    for i, (mx, my) in enumerate(sites, start=1):
        if insert_dia <= 0 or insert_depth <= 0:
            continue
        _post_bore_cylinder(
            lid, f"PicoLidInsert{i}", mx, my,
            insert_dia / 2, insert_depth, lid_top - insert_depth / 2)


def _cut_pico_cover_screw_holes(cover, sites, cover_top_z, through_depth, screw_dia,
                                countersink, cs_dia, cs_depth):
    zc = cover_top_z - through_depth / 2
    for i, (mx, my) in enumerate(sites, start=1):
        bpy.ops.mesh.primitive_cylinder_add(
            radius=screw_dia / 2, depth=through_depth + 0.04, vertices=16,
            location=(mx, my, zc))
        hole = bpy.context.object
        _apply_transform(hole)
        _boolean_cut(cover, hole, f"PicoCoverScrew{i}")
        bpy.data.objects.remove(hole)
        if countersink:
            bpy.ops.mesh.primitive_cylinder_add(
                radius=cs_dia / 2, depth=cs_depth, vertices=16,
                location=(mx, my, cover_top_z - cs_depth / 2))
            cs = bpy.context.object
            _apply_transform(cs)
            _boolean_cut(cover, cs, f"PicoCoverCS{i}")
            bpy.data.objects.remove(cs)


def _place_on_back_opening(obj, side, z, x_min, x_max, y_tip):
    """Snap on a back-facing door. Tab hangs +Y into the bay, hook points ±X."""
    if side == "RIGHT":
        obj.location = (x_max, y_tip, z)
        obj.rotation_euler = (-math.pi / 2, 0.0, 0.0)
    else:
        obj.location = (x_min, y_tip, z)
        obj.rotation_euler = (-math.pi / 2, 0.0, math.pi)
    _apply_transform(obj)


def _set_solid_material_shading():
    """Force Solid + Material so the 1mm black engravings are visible."""
    screens = []
    wm = getattr(bpy.context, "window_manager", None)
    if wm is not None:
        screens.extend(window.screen for window in wm.windows if window.screen)
    screen = getattr(bpy.context, "screen", None)
    if screen is not None:
        screens.append(screen)

    n = 0
    for screen in screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            for space in area.spaces:
                if space.type != "VIEW_3D":
                    continue
                shading = space.shading
                shading.type = "SOLID"
                shading.light = "STUDIO"
                shading.color_type = "MATERIAL"
                shading.show_cavity = True
                if hasattr(shading, "show_xray"):
                    shading.show_xray = False
                if hasattr(shading, "use_xray"):
                    shading.use_xray = False
                if hasattr(space.overlay, "show_wireframes"):
                    space.overlay.show_wireframes = False
                n += 1
    print(f"VIEW: set {n} 3D view(s) to Solid / Material")


def _front_logo_size(islands, want_w):
    xs = [p[0] for outer, _holes in islands for p in outer]
    ys = [p[1] for outer, _holes in islands for p in outer]
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    pw = max(maxx - minx, 1e-6)
    ph = max(maxy - miny, 1e-6)
    return (minx + maxx) / 2, (miny + maxy) / 2, pw, ph, want_w, want_w * (ph / pw)


def _place_front_logo(islands, cx_p, cy_p, pw, ph, width, height, z_center, name):
    mapper = lambda x, y: ((x - cx_p) / pw * width, (cy_p - y) / ph * height)
    thick = _logo_cut_thickness(UNICORN_DEPTH)
    _purge_standalone_logo(name)
    depth = _logo_plaque_depth(UNICORN_DEPTH)
    if _logo_plaque_mode():
        obj, n_pts, n_holes, n_islands = _build_plaque(
            islands, mapper, thick, name, join=True)
        if obj is None:
            print(f"{name}: logo build failed")
            return
        off = _logo_glue_offset()
        obj.location = (0.0, BOX_WIDTH / 2 + off + UNICORN_DEPTH / 2, z_center)
        obj.rotation_euler[0] = -math.pi / 2
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        _assign_engrave_color(obj)
        print(f"{name}: {width*10:.1f} x {height*10:.1f}mm plaque, {n_islands} islands, "
              f"{n_holes} holes, {n_pts} pts, z={z_center*10:.1f}mm")
    else:
        parts, n_pts, n_holes, n_islands = _build_plaque(
            islands, mapper, thick, name, include_backing=False, join=False)
        if not parts:
            print(f"{name}: logo build failed")
            return
        for part in parts:
            _orient_front_wall_cutter(part, z_center, depth)
        if _engrave_parts_into(box, parts, f"{name}Engrave"):
            print(f"{name}: {width*10:.1f} x {height*10:.1f}mm engraved on front, "
                  f"{n_islands} islands, {n_holes} holes, {n_pts} pts, "
                  f"z={z_center*10:.1f}mm, depth={depth*10:.2f}mm")
        else:
            print(f"{name}: engrave failed")


def _install_front_logos():
    """Engrave front-panel logos after all other BoxBase booleans."""
    for islands, cx, cy, pw, ph, w, h, z_center, name in front_logo_jobs:
        _place_front_logo(islands, cx, cy, pw, ph, w, h, z_center, name)


# Corner posts on BoxBase (before wall cutouts).
if LID_MOUNT_ENABLED:
    lid_mount_sites[:] = _create_corner_posts_on_box(
        box, BOX_FLOOR, BOX_HEIGHT, inner_x, inner_y)[0]
    _ph = POST_HEIGHT if POST_HEIGHT is not None else (
        BOX_HEIGHT - BOX_FLOOR - POST_TOP_BELOW_RIM)
    if SUPPORT_POLE_FUSE_INTO_BOX:
        print(f"SUPPORT POLES: 4 corners on BoxBase — {_ph*10:.0f}mm tall, "
              f"M3 insert {SUPPORT_POLE_INSERT_DIA*10:.1f}x{SUPPORT_POLE_INSERT_DEPTH*10:.1f}mm "
              f"(select BoxBase; lid solid, no corner holes)")
    else:
        print(f"SUPPORT POLES: 4 objects in '{SUPPORT_POLE_COLLECTION}' — "
              f"{POST_WIDTH*10:.1f}x{POST_DEPTH*10:.1f}x{_ph*10:.0f}mm")

uni_islands = _silhouette_islands(UNICORN_IMAGE) if UNICORN_ENABLED and os.path.exists(UNICORN_IMAGE) else []
keys_islands = (_silhouette_islands(RAINBOW_KEYS_IMAGE, min_island=ENGRAVE_TEXT_MIN_ISLAND)
                if RAINBOW_KEYS_ENABLED and os.path.exists(RAINBOW_KEYS_IMAGE) else [])
if UNICORN_ENABLED and not uni_islands:
    print("UNICORN: image missing or no silhouette" if not os.path.exists(UNICORN_IMAGE)
          else "UNICORN: could not extract a closed silhouette")
if RAINBOW_KEYS_ENABLED and not keys_islands:
    print("RAINBOW KEYS: image missing or no silhouette" if not os.path.exists(RAINBOW_KEYS_IMAGE)
          else "RAINBOW KEYS: could not extract a closed silhouette")

front_stack = []
if uni_islands:
    front_stack.append(("Unicorn",) + _front_logo_size(uni_islands, UNICORN_WIDTH) + (uni_islands,))

if front_stack:
    avail_h = BOX_HEIGHT - 2 * UNICORN_MARGIN_Z
    gaps = RAINBOW_KEYS_GAP * (len(front_stack) - 1)
    total_h = sum(item[6] for item in front_stack) + gaps
    if total_h > avail_h:
        extra = total_h - avail_h
        resized = []
        for name, cx, cy, pw, ph, w, h, islands in front_stack:
            if extra > 0 and name != "Unicorn" and h > extra + 0.4:
                new_h = h - extra
                extra = 0
                w = w * (new_h / h)
                h = new_h
            resized.append((name, cx, cy, pw, ph, w, h, islands))
        front_stack = resized
        total_h = sum(item[6] for item in front_stack) + gaps
        if total_h > avail_h:
            scale = avail_h / total_h
            front_stack = [
                (name, cx, cy, pw, ph, w * scale, h * scale, islands)
                for name, cx, cy, pw, ph, w, h, islands in front_stack
            ]
            total_h = avail_h
    z_top = BOX_HEIGHT / 2 + total_h / 2
    z_cursor = z_top
    for name, cx, cy, pw, ph, w, h, islands in front_stack:
        z_center = z_cursor - h / 2
        if _logo_plaque_mode():
            _place_front_logo(islands, cx, cy, pw, ph, w, h, z_center, name)
        else:
            front_logo_jobs.append(
                (islands, cx, cy, pw, ph, w, h, z_center, name))
        z_cursor = z_center - h / 2 - RAINBOW_KEYS_GAP

# === RGB BASE + LEDGES ON THE FRONT/BACK WALLS ===
# Base keeps the keypad width (X). It only extends in Y to the walls.
# Ledges are flush shelves, not posts in the electronics bay.
pcb_center_x = GRID_CENTER_X - BUTTON_OFFSET_X
pcb_center_y = GRID_CENTER_Y
base_gap = 0.02
base_w = KEYPAD_LENGTH + 0.40
base_d = BOX_WIDTH - 2 * BOX_WALL - base_gap
ledge_x_inset = WALL_LEDGE_WIDTH / 2
wall_support_positions = [
    (pcb_center_x - base_w / 2 + ledge_x_inset, 1),
    (pcb_center_x + base_w / 2 - ledge_x_inset, 1),
    (pcb_center_x - base_w / 2 + ledge_x_inset, -1),
    (pcb_center_x + base_w / 2 - ledge_x_inset, -1),
]

elec_ledge_top = (
    BOX_FLOOR + KEYPAD_STANDOFF_HEIGHT
    - ELEC_SHELF_CLEARANCE - ELEC_SHELF_THICKNESS)


def _wall_side_name(sy):
    return "FRONT" if sy > 0 else "BACK"


def _ledge_mount_xy(px, sy):
    return _ledge_hole_xy(_wall_side_name(sy), px)


def _add_shelf_mounts(z_top, prefix, ledge_parts_out=None):
    separate = KEYPAD_LEDGE_PRINT_SEPARATE and ledge_parts_out is not None
    for i, (px, sy) in enumerate(wall_support_positions):
        side = _wall_side_name(sy)
        tag = f"{prefix}{i}"
        if separate:
            part = add_wall_mount_ledge(
                None, side, px, z_top, tag, fuse=False)
            ledge_parts_out.append(part)
        else:
            add_wall_mount_ledge(box, side, px, z_top, tag, fuse=True)


def _mark_ledge_glue_seats(z_top, tag):
    """Shallow pockets on the inner wall — same footprint as each WallLedges bracket."""
    if not (KEYPAD_LEDGE_PRINT_SEPARATE and KEYPAD_LEDGE_GLUE_MARKS):
        return
    guide_d = KEYPAD_LEDGE_GLUE_GUIDE_DEPTH
    for i, (px, sy) in enumerate(wall_support_positions):
        side = _wall_side_name(sy)
        cx, cy, cz, dx, dy, dz = _ledge_block_layout(side, px, z_top)
        if side in ("FRONT", "BACK"):
            inner_face = sy * inner_y
            cutter_face = inner_face + sy * (guide_d / 2 + 0.01)
            loc = (cx, cutter_face, cz)
            dims = (dx, guide_d + 0.04, dz + 0.02)
        else:
            inner_face = -inner_x if side == "LEFT" else inner_x
            sx = -1 if side == "LEFT" else 1
            cutter_face = inner_face + sx * (guide_d / 2 + 0.01)
            loc = (cutter_face, cy, cz)
            dims = (guide_d + 0.04, dy, dz + 0.02)
        bpy.ops.mesh.primitive_cube_add(size=2, location=loc)
        mark = bpy.context.object
        mark.dimensions = dims
        _apply_transform(mark)
        _boolean_cut(box, mark, f"{tag}GlueMark{i}")
        _remove_mesh_object(mark)
        engrave_paints.append(("BoxBase", (
            cx - dx / 2, cx + dx / 2,
            cy - dy / 2, cy + dy / 2,
            cz - dz / 2, cz + dz / 2,
        )))


def _install_shelf_wall_ledges():
    """Run after all other BoxBase booleans so later cuts cannot erase ledges."""
    if not KEYPAD_STANDOFFS_ENABLED:
        return
    wall_ledge_z = BOX_FLOOR + KEYPAD_STANDOFF_HEIGHT
    all_wall_ledges = [] if KEYPAD_LEDGE_PRINT_SEPARATE else None
    _add_shelf_mounts(wall_ledge_z, "Wall", all_wall_ledges)
    _mark_ledge_glue_seats(wall_ledge_z, "Wall")
    n_ledge_brackets = 4
    if ELEC_SHELF_ENABLED:
        _add_shelf_mounts(elec_ledge_top, "Elec", all_wall_ledges)
        _mark_ledge_glue_seats(elec_ledge_top, "Elec")
        n_ledge_brackets = 8
    if all_wall_ledges:
        _join_objects(all_wall_ledges, "WallLedges")
        print(f"WALL LEDGES: {n_ledge_brackets} brackets in one object — "
              f"blind M3 bore {M3_INSERT_HOLE_D_MM:.1f}x{M3_INSERT_DEPTH_MM:.1f}mm "
              f"from ledge top")
    elif not KEYPAD_LEDGE_PRINT_SEPARATE:
        print(f"WALL LEDGES: {n_ledge_brackets} fused into BoxBase — "
              f"M3 bore {M3_INSERT_HOLE_D_MM:.1f}x{M3_INSERT_DEPTH_MM:.1f}mm, "
              f"ledge {WALL_LEDGE_WIDTH_MM:.0f}x{WALL_LEDGE_DEPTH_MM:.0f}x"
              f"{WALL_LEDGE_HEIGHT_MM:.0f}mm")
    if KEYPAD_LEDGE_PRINT_SEPARATE and KEYPAD_LEDGE_GLUE_MARKS:
        print(f"LEDGE GLUE GUIDES: {KEYPAD_LEDGE_GLUE_GUIDE_DEPTH*10:.1f}mm pockets on "
              f"BoxBase inner walls (4 @ {wall_ledge_z*10:.0f}mm"
              + (f", 4 @ {elec_ledge_top*10:.0f}mm" if ELEC_SHELF_ENABLED else "")
              + ") — paint dark in Solid/Material view")
    if not KEYPAD_LEDGE_PRINT_SEPARATE:
        _mesh_remove_doubles(box)


def _make_keypad_plate(name, z_bottom, thickness, hole_prefix, plate_w=None):
    z_c = z_bottom + thickness / 2
    shelf_w = base_w if plate_w is None else plate_w
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        pcb_center_x, pcb_center_y, z_c))
    plate = bpy.context.object
    plate.dimensions = (shelf_w, base_d, thickness)
    _apply_transform(plate)
    plate.name = name
    for i, (px, sy) in enumerate(wall_support_positions):
        mount_x, mount_y = _ledge_mount_xy(px, sy)
        bpy.ops.mesh.primitive_cylinder_add(
            radius=KEYPAD_SHELF_SCREW_DIA / 2,
            depth=thickness + 0.20,
            vertices=16,
            location=(mount_x, mount_y, z_c),
            rotation=(0.0, 0.0, 0.0))
        hole = bpy.context.object
        _apply_transform(hole)
        _boolean_cut(plate, hole, f"{hole_prefix}Hole{i}")
        bpy.data.objects.remove(hole)
    return plate

if KEYPAD_BASE_ENABLED:
    lower_z = BOX_FLOOR + KEYPAD_STANDOFF_HEIGHT
    top_elec_shelf = _make_keypad_plate(
        "TopElecShelf", lower_z, KEYPAD_BASE_THICKNESS, hole_prefix="TopShelf",
        plate_w=TOP_ELEC_SHELF_WIDTH)

    def _add_cable_slot(plate, z_bottom, thickness, tag):
        slot_x = pcb_center_x - base_w / 2 + WALL_LEDGE_WIDTH + CABLE_SLOT_W / 2 + 0.20
        bpy.ops.mesh.primitive_cube_add(size=2, location=(
            slot_x, 0.0, z_bottom + thickness / 2))
        slot = bpy.context.object
        slot.dimensions = (CABLE_SLOT_W, CABLE_SLOT_D, thickness + 0.20)
        _apply_transform(slot)
        _boolean_cut(plate, slot, f"{tag}CableSlot")
        bpy.data.objects.remove(slot)

    def _add_shelf_rect_through(plate, z_bottom, thickness, cx, cy, size_x, size_y, tag):
        z_c = z_bottom + thickness / 2
        bpy.ops.mesh.primitive_cube_add(size=2, location=(cx, cy, z_c))
        cutter = bpy.context.object
        cutter.dimensions = (size_x, size_y, thickness + 0.20)
        _apply_transform(cutter)
        _boolean_cut(plate, cutter, tag)
        bpy.data.objects.remove(cutter)

    def _add_shelf_glue_pocket(plate, shelf_name, z_bottom, thickness, cx, cy,
                               size_x, size_y, depth, tag):
        """Shallow top-face pocket + dark paint for glue alignment."""
        z_c = z_bottom + thickness - depth / 2
        bpy.ops.mesh.primitive_cube_add(size=2, location=(cx, cy, z_c))
        cutter = bpy.context.object
        cutter.dimensions = (size_x, size_y, depth + 0.04)
        _apply_transform(cutter)
        _boolean_cut(plate, cutter, f"{tag}AmpGlue")
        bpy.data.objects.remove(cutter)
        if AMP_GLUE_MARK_PAINT:
            z_top = z_bottom + thickness
            engrave_paints.append((shelf_name, (
                cx - size_x / 2, cx + size_x / 2,
                cy - size_y / 2, cy + size_y / 2,
                z_top - depth - 0.02, z_top + 0.02,
            )))

    def _add_vs1053_header_cutouts(plate, z_bottom, thickness, tag):
        clr = VS1053_HDR_CLEARANCE_MM / 10.0
        row_w = VS1053_HDR_ROW_WIDTH_MM / 10.0 + 2 * clr
        long_len = VS1053_HDR_LONG_LEN_MM / 10.0 + 2 * clr
        short_len = VS1053_HDR_SHORT_LEN_MM / 10.0 + 2 * clr
        spacing = VS1053_HDR_ROW_SPACING_MM / 10.0
        pat_cx = pcb_center_x + VS1053_HDR_CENTER_X_MM / 10.0
        pat_cy = pcb_center_y + VS1053_HDR_CENTER_Y_MM / 10.0
        rows = (
            (long_len, pat_cy + spacing / 2),
            (short_len, pat_cy - spacing / 2),
        )
        if not VS1053_HDR_LONG_ON_POS_Y:
            rows = ((short_len, pat_cy + spacing / 2), (long_len, pat_cy - spacing / 2))
        for i, (row_len, row_cy) in enumerate(rows):
            if VS1053_HDR_LENGTH_ALONG_X:
                sx, sy = row_len, row_w
            else:
                sx, sy = row_w, row_len
            _add_shelf_rect_through(
                plate, z_bottom, thickness, pat_cx, row_cy, sx, sy,
                f"{tag}VS1053Hdr{i}")

    def _add_keypad_rails(plate, z_bottom, thickness, tag):
        rail_len = KEYPAD_LENGTH - 1.60
        rail_z = z_bottom - KEYPAD_RAIL_HEIGHT / 2
        for i, sy in enumerate((-1, 1)):
            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                pcb_center_x,
                pcb_center_y + sy * (KEYPAD_WIDTH / 2 - KEYPAD_RAIL_WIDTH / 2),
                rail_z))
            rail = bpy.context.object
            rail.dimensions = (rail_len, KEYPAD_RAIL_WIDTH, KEYPAD_RAIL_HEIGHT)
            _apply_transform(rail)
            keypad_rail_boxes.append((
                pcb_center_x - rail_len / 2, pcb_center_x + rail_len / 2,
                pcb_center_y + sy * (KEYPAD_WIDTH / 2 - KEYPAD_RAIL_WIDTH / 2)
                - KEYPAD_RAIL_WIDTH / 2,
                pcb_center_y + sy * (KEYPAD_WIDTH / 2 - KEYPAD_RAIL_WIDTH / 2)
                + KEYPAD_RAIL_WIDTH / 2))
            _boolean_union(plate, rail, f"{tag}Rail{i}")
            bpy.data.objects.remove(rail)

    _add_keypad_rails(top_elec_shelf, lower_z, KEYPAD_BASE_THICKNESS, "TopShelf")
    _top_cable_x = (
        pcb_center_x - TOP_ELEC_SHELF_WIDTH / 2
        + WALL_LEDGE_WIDTH + TOP_ELEC_SHELF_CABLE_SLOT_W / 2 + 0.20)
    _top_cable_y = pcb_center_y + TOP_ELEC_SHELF_CABLE_SLOT_Y
    _add_shelf_rect_through(
        top_elec_shelf, lower_z, KEYPAD_BASE_THICKNESS,
        _top_cable_x, _top_cable_y,
        TOP_ELEC_SHELF_CABLE_SLOT_W, TOP_ELEC_SHELF_CABLE_SLOT_D,
        "TopShelfCable")
    if ELEC_SHELF_ENABLED:
        bottom_elec_shelf = _make_keypad_plate(
            "BottomElecShelf", elec_ledge_top, KEYPAD_BASE_THICKNESS,
            hole_prefix="BottomShelf")
        if ELEC_SHELF_CABLE_SLOT_ENABLED:
            _add_cable_slot(
                bottom_elec_shelf, elec_ledge_top, KEYPAD_BASE_THICKNESS, "BottomShelf")
        _add_vs1053_header_cutouts(
            bottom_elec_shelf, elec_ledge_top, KEYPAD_BASE_THICKNESS, "BottomShelf")
        if AMP_GLUE_MARK_ENABLED:
            _amp_w = AMP_FOOTPRINT_X_MM / 10.0
            _amp_d = AMP_FOOTPRINT_Y_MM / 10.0
            _amp_depth = AMP_GLUE_MARK_DEPTH_MM / 10.0
            _amp_cx = (
                pcb_center_x - base_w / 2
                + AMP_GLUE_LEFT_INSET_MM / 10.0 + _amp_w / 2)
            _amp_cy = pcb_center_y + AMP_GLUE_CENTER_Y_MM / 10.0
            _add_shelf_glue_pocket(
                bottom_elec_shelf, "BottomElecShelf", elec_ledge_top,
                KEYPAD_BASE_THICKNESS, _amp_cx, _amp_cy, _amp_w, _amp_d, _amp_depth,
                "BottomShelf")
        ledge_note = (
            "WallLedges STL (8 brackets, M3 inserts)"
            if KEYPAD_LEDGE_PRINT_SEPARATE else "ledges fused in BoxBase")
        print(f"SHELVES: TopElecShelf at {(lower_z)*10:.0f}mm "
              f"({TOP_ELEC_SHELF_WIDTH*10:.0f}x{base_d*10:.0f}mm, "
              f"{TOP_ELEC_SHELF_CABLE_SLOT_W*10:.1f}x"
              f"{TOP_ELEC_SHELF_CABLE_SLOT_D*10:.0f}mm cable slot on left edge), "
              f"BottomElecShelf at {elec_ledge_top*10:.0f}mm "
              f"({ELEC_SHELF_CLEARANCE*10:.0f}mm for VS1053 + SD, "
              f"amp glue {AMP_FOOTPRINT_X_MM:.0f}x{AMP_FOOTPRINT_Y_MM:.0f}mm), "
              f"{base_w*10:.0f}x{base_d*10:.0f}mm, "
              f"VS1053 headers {VS1053_HDR_LONG_LEN_MM:.0f}/{VS1053_HDR_SHORT_LEN_MM:.0f}mm "
              f"@ {VS1053_HDR_ROW_SPACING_MM:.1f}mm row spacing, "
              f"4x {KEYPAD_SHELF_SCREW_DIA*10:.1f}mm screw holes per shelf, {ledge_note}")
    else:
        ledge_note = (
            "WallLedges STL (4 brackets, M3 inserts)"
            if KEYPAD_LEDGE_PRINT_SEPARATE else "ledges fused in BoxBase")
        print(f"TOP ELEC SHELF: {TOP_ELEC_SHELF_WIDTH*10:.0f}x{base_d*10:.0f}mm at "
              f"{lower_z*10:.0f}mm, "
              f"{TOP_ELEC_SHELF_CABLE_SLOT_W*10:.1f}x"
              f"{TOP_ELEC_SHELF_CABLE_SLOT_D*10:.0f}mm cable slot on left edge, "
              f"4x {KEYPAD_SHELF_SCREW_DIA*10:.1f}mm holes into wall inserts, {ledge_note}")

# === USB-C CUTOUT ===
if USB_ENABLED:
    # The connector sits on the top face of the Pico board
    usb_z = PICO_PCB_TOP_Z + USB_HEIGHT/2 + USB_Z_TRIM
    usb_y = -BOX_WIDTH/2
    
    usb_x = PICO_CENTER_X if USB_X_OFFSET is None else USB_X_OFFSET
    bpy.ops.mesh.primitive_cube_add(size=2, location=(usb_x, usb_y, usb_z))
    usb_cut = bpy.context.object
    usb_cut.dimensions = (USB_WIDTH, BOX_WALL * 3, USB_HEIGHT)
    bpy.ops.object.transform_apply(scale=True)
    
    box.modifiers.new("USB", 'BOOLEAN').operation = 'DIFFERENCE'
    box.modifiers["USB"].object = usb_cut
    box.modifiers["USB"].solver = 'EXACT'
    bpy.context.view_layer.objects.active = box
    bpy.ops.object.modifier_apply(modifier="USB")
    bpy.data.objects.remove(usb_cut)

# === POWER BANK BAY (back wall, below the Pico) ===
if POWER_BANK_ENABLED:
    pb_cx = 0.0
    pb_bot = POWER_BANK_WALL
    pb_top = pb_bot + POWER_BANK_HEIGHT
    pb_left = pb_cx - POWER_BANK_WIDTH / 2
    pb_right = pb_cx + POWER_BANK_WIDTH / 2
    box_back = -BOX_WIDTH / 2
    opening_y = box_back - POWER_BANK_DEPTH
    wall = POWER_BANK_WALL

    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        pb_cx,
        box_back - POWER_BANK_DEPTH / 2 - wall / 2,
        (pb_top + pb_bot) / 2))
    bay = bpy.context.object
    bay.dimensions = (
        POWER_BANK_WIDTH + 2 * wall,
        POWER_BANK_DEPTH + wall,
        POWER_BANK_HEIGHT + 2 * wall)
    _apply_transform(bay)

    # Hollow the bay and punch the door face. Stop short of the main box wall
    # so the enclosure back is not opened (only the removable door is).
    cavity_y_max = box_back - 0.08
    cavity_y_min = opening_y - wall - 0.20
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        pb_cx,
        (cavity_y_min + cavity_y_max) / 2,
        (pb_top + pb_bot) / 2))
    cavity = bpy.context.object
    cavity.dimensions = (
        POWER_BANK_WIDTH,
        cavity_y_max - cavity_y_min,
        POWER_BANK_HEIGHT)
    _apply_transform(cavity)
    _boolean_cut(bay, cavity, "PBCavity")
    bpy.data.objects.remove(cavity)

    if POWER_BANK_CORNER_RADIUS > 0:
        bpy.context.view_layer.objects.active = bay
        bevel = bay.modifiers.new("Bevel", 'BEVEL')
        bevel.width = POWER_BANK_CORNER_RADIUS
        bevel.segments = 6
        bevel.limit_method = 'ANGLE'
        bevel.angle_limit = 1.0472
        bpy.ops.object.modifier_apply(modifier="Bevel")

    bay.name = "PowerBankBay"

    # Guarantee the door face is open (bay stays a separate printable part).
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        pb_cx, opening_y - wall / 2, (pb_top + pb_bot) / 2))
    opener = bpy.context.object
    opener.dimensions = (
        POWER_BANK_WIDTH,
        wall + 0.40,
        POWER_BANK_HEIGHT)
    _apply_transform(opener)
    _boolean_cut(bay, opener, "PBDoorOpening")
    bpy.data.objects.remove(opener)

    # 45° side fins at the bay/box joint (print upright, no extra supports)
    if POWER_BANK_GUSSET_ENABLED and POWER_BANK_GUSSET_THICKNESS > 0:
        g = POWER_BANK_GUSSET_THICKNESS
        gusset_h = min(POWER_BANK_GUSSET_HEIGHT, POWER_BANK_HEIGHT * 0.90)
        gusset_z = (pb_bot + pb_top) / 2
        for i, sx in enumerate((-1, 1)):
            profile = [(0.0, 0.0), (sx * g, 0.0), (0.0, g)]
            fin = _mesh_from_profile(f"PBGusset_{i}", profile, gusset_h)
            gx = (pb_left - wall) if sx < 0 else (pb_right + wall)
            fin.location = (gx, box_back, gusset_z)
            fin.rotation_euler = (math.pi / 2, 0.0, 0.0)
            _apply_transform(fin)
            if POWER_BANK_CORNER_RADIUS > 0:
                bpy.context.view_layer.objects.active = fin
                bevel = fin.modifiers.new("Bevel", 'BEVEL')
                bevel.width = min(0.08, g * 0.12)
                bevel.segments = 3
                bevel.limit_method = 'ANGLE'
                bevel.angle_limit = 1.0472
                bpy.ops.object.modifier_apply(modifier="Bevel")
            _boolean_union(bay, fin, f"PBGusset{i}")
            bpy.data.objects.remove(fin)
            pb_gusset_boxes.append((
                min(gx, gx + sx * g), max(gx, gx + sx * g),
                box_back - g, box_back,
                gusset_z - gusset_h / 2, gusset_z + gusset_h / 2))

    # Cable channel in the bay roof, long enough that the cable is not bent at the wall
    cable_inset = POWER_BANK_CABLE_W / 2 + 0.25
    cable_x = min(max(PICO_CENTER_X, pb_left + cable_inset), pb_right - cable_inset)
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        cable_x,
        box_back - POWER_BANK_CABLE_CHANNEL / 2,
        pb_top + wall / 2))
    cable = bpy.context.object
    cable.dimensions = (
        POWER_BANK_CABLE_W,
        POWER_BANK_CABLE_CHANNEL + wall,
        max(wall + 0.20, POWER_BANK_CABLE_H))
    _apply_transform(cable)
    _boolean_cut(bay, cable, "PBCable")
    pb_cable_box = (
        cable_x - POWER_BANK_CABLE_W / 2, cable_x + POWER_BANK_CABLE_W / 2,
        box_back - POWER_BANK_CABLE_CHANNEL, box_back + wall,
        pb_top - POWER_BANK_CABLE_H / 2, pb_top + wall)
    bpy.data.objects.remove(cable)

    if POWER_BANK_SWITCH_HOLE:
        sw_inset = POWER_BANK_SWITCH_HOLE_W / 2 + 0.40
        if TOGGLE_SIDE == 'LEFT':
            sw_x = pb_left + sw_inset
        else:
            sw_x = pb_right - sw_inset
        sw_z = BOX_FLOOR + TOGGLE_Z_OFFSET + TOGGLE_HEIGHT / 2
        sw_z = min(max(sw_z, pb_bot + 0.55), pb_top - 0.40)
        bpy.ops.mesh.primitive_cube_add(size=2, location=(
            sw_x, box_back, sw_z))
        sw_hole = bpy.context.object
        sw_hole.dimensions = (
            POWER_BANK_SWITCH_HOLE_W,
            BOX_WALL * 4,
            POWER_BANK_SWITCH_HOLE_H)
        _apply_transform(sw_hole)
        _boolean_cut(box, sw_hole, "PBSwitchHole")
        bpy.data.objects.remove(sw_hole)

    if POWER_BANK_MOUNT_ENABLED:
        mount_xs = (pb_left + POWER_BANK_MOUNT_INSET_X, pb_right - POWER_BANK_MOUNT_INSET_X)
        mount_zs = (pb_bot + POWER_BANK_MOUNT_INSET_Z, pb_top - POWER_BANK_MOUNT_INSET_Z)
        mount_sites = (
            (mount_xs[0], mount_zs[0]),
            (mount_xs[1], mount_zs[0]),
            (mount_xs[0], mount_zs[1]),
            (mount_xs[1], mount_zs[1]),
        )
        bay_inner_back_y = box_back - wall
        for i, (mx, mz) in enumerate(mount_sites):
            # Blind pocket in rear shell only (no protruding bosses into the bay).
            bpy.ops.mesh.primitive_cylinder_add(
                radius=POWER_BANK_INSERT_HOLE_DIA / 2,
                depth=POWER_BANK_INSERT_DEPTH + 0.02,
                vertices=24,
                location=(
                    mx,
                    bay_inner_back_y + POWER_BANK_INSERT_DEPTH / 2,
                    mz))
            pocket = bpy.context.object
            pocket.rotation_euler = (math.pi / 2, 0.0, 0.0)
            _apply_transform(pocket)
            _boolean_cut(bay, pocket, f"PBInsert{i}")
            bpy.data.objects.remove(pocket)

            bpy.ops.mesh.primitive_cylinder_add(
                radius=POWER_BANK_SCREW_CLEAR_DIA / 2,
                depth=BOX_WALL * 5,
                vertices=24,
                location=(mx, box_back, mz))
            screw_hole = bpy.context.object
            screw_hole.rotation_euler = (math.pi / 2, 0.0, 0.0)
            _apply_transform(screw_hole)
            _boolean_cut(box, screw_hole, f"PBMount{i}")
            bpy.data.objects.remove(screw_hole)

        print(f"POWER BANK MOUNT: 4x insert pockets in bay rear wall "
              f"({INSERT_HARDWARE_M3_BORE_DIA_MM:.1f}mm bore for "
              f"{INSERT_HARDWARE_M3_INSERT_OD_MM:.1f}mm insert), "
              f"{POWER_BANK_SCREW_CLEAR_DIA*10:.1f}mm screw holes in box")
        _mesh_remove_doubles(bay)
        _mesh_remove_doubles(box)

    # Snap-fit door on the back of the bay
    lid_y = opening_y - POWER_BANK_LID_THICKNESS / 2
    pb_door_y = lid_y
    pb_opening_y = opening_y
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        pb_cx, lid_y, (pb_top + pb_bot) / 2))
    pb_lid = bpy.context.object
    pb_lid.dimensions = (
        POWER_BANK_WIDTH + 2 * POWER_BANK_LID_LIP,
        POWER_BANK_LID_THICKNESS,
        POWER_BANK_HEIGHT + 2 * POWER_BANK_LID_LIP)
    _apply_transform(pb_lid)
    pb_lid.name = "PowerBankLid"

    if POWER_BANK_LID_BEVEL and POWER_BANK_CORNER_RADIUS > 0:
        bpy.context.view_layer.objects.active = pb_lid
        bevel = pb_lid.modifiers.new("Bevel", 'BEVEL')
        bevel.width = POWER_BANK_CORNER_RADIUS
        bevel.segments = 6
        bevel.limit_method = 'ANGLE'
        bevel.angle_limit = 1.0472
        bpy.ops.object.modifier_apply(modifier="Bevel")

    if POWER_BANK_LID_SNAP:
        tab_zs = (
            pb_bot + SNAP_TAB_CORNER_INSET + SNAP_TAB_WIDTH / 2,
            pb_top - SNAP_TAB_CORNER_INSET - SNAP_TAB_WIDTH / 2,
        )
        tab_sites = [
            ("LEFT", tab_zs[0]),
            ("LEFT", tab_zs[1]),
            ("RIGHT", tab_zs[0]),
            ("RIGHT", tab_zs[1]),
        ]
        y_tip = opening_y + SNAP_TAB_LENGTH
        recv_y = opening_y + 0.02
        pb_clr = POWER_BANK_SNAP_CLEARANCE

        for i, (side, tz) in enumerate(tab_sites, start=1):
            tab = _make_snap_tab(f"PowerBankSnapTab_{i}")
            _place_on_back_opening(tab, side, tz, pb_left, pb_right, y_tip)
            _parent_keep(tab, pb_lid)

            recv = _make_snap_receiver(f"PowerBankSnapReceiver_{i}", pb_clr)
            _place_on_back_opening(recv, side, tz, pb_left, pb_right, recv_y)
            _parent_keep(recv, bay)

            wall_x = pb_right if side == "RIGHT" else pb_left
            into = 1.0 if side == "RIGHT" else -1.0
            pocket_d = SNAP_HOOK_DEPTH + pb_clr + 0.10
            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                wall_x + into * pocket_d / 2,
                opening_y + (POWER_BANK_DEPTH - SNAP_ENGAGE_DEPTH) / 2,
                tz))
            pocket = bpy.context.object
            pocket.dimensions = (
                pocket_d,
                POWER_BANK_DEPTH - SNAP_ENGAGE_DEPTH + 0.08,
                SNAP_TAB_WIDTH + 2 * pb_clr)
            _apply_transform(pocket)
            _boolean_cut(bay, pocket, f"PBSnapPocket{i}")
            bpy.data.objects.remove(pocket)

            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                wall_x + into * SNAP_LEAD_IN / 2,
                opening_y,
                tz))
            chamfer = bpy.context.object
            chamfer.dimensions = (
                SNAP_LEAD_IN * 1.6,
                SNAP_LEAD_IN * 1.6,
                SNAP_TAB_WIDTH + 2 * pb_clr)
            chamfer.rotation_euler = (0.0, 0.0, math.radians(45.0) * into)
            _apply_transform(chamfer)
            _boolean_cut(bay, chamfer, f"PBSnapLead{i}")
            bpy.data.objects.remove(chamfer)

    # Inner perimeter rib (optional; off for a flat inner face)
    if POWER_BANK_DOOR_RIB > 0:
        rib_y = lid_y + POWER_BANK_LID_THICKNESS / 2 + POWER_BANK_DOOR_RIB / 2
        door_w = POWER_BANK_WIDTH + 2 * POWER_BANK_LID_LIP
        door_h = POWER_BANK_HEIGHT + 2 * POWER_BANK_LID_LIP
        inset = POWER_BANK_DOOR_RIB_INSET
        bar_w = 0.40
        z_mid = (pb_top + pb_bot) / 2
        bars = (
            (pb_cx, rib_y, z_mid + (door_h / 2 - inset - bar_w / 2),
             door_w - 2 * inset, POWER_BANK_DOOR_RIB, bar_w),
            (pb_cx, rib_y, z_mid - (door_h / 2 - inset - bar_w / 2),
             door_w - 2 * inset, POWER_BANK_DOOR_RIB, bar_w),
            (pb_cx - (door_w / 2 - inset - bar_w / 2), rib_y, z_mid,
             bar_w, POWER_BANK_DOOR_RIB, door_h - 2 * inset - 2 * bar_w),
            (pb_cx + (door_w / 2 - inset - bar_w / 2), rib_y, z_mid,
             bar_w, POWER_BANK_DOOR_RIB, door_h - 2 * inset - 2 * bar_w),
        )
        for i, (bx, by, bz, dx, dy, dz) in enumerate(bars):
            bpy.ops.mesh.primitive_cube_add(size=2, location=(bx, by, bz))
            bar = bpy.context.object
            bar.dimensions = (dx, dy, dz)
            _apply_transform(bar)
            _boolean_union(pb_lid, bar, f"PBDoorRib{i}")
            bpy.data.objects.remove(bar)

    if POWER_BANK_LID_SNAP:
        for tag, wx in (("L", pb_left - POWER_BANK_LID_LIP), ("R", pb_right + POWER_BANK_LID_LIP)):
            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                wx, lid_y, (pb_top + pb_bot) / 2))
            slot = bpy.context.object
            slot.dimensions = (0.22, POWER_BANK_LID_THICKNESS + 0.06, SNAP_RELEASE_WIDTH)
            _apply_transform(slot)
            _boolean_cut(pb_lid, slot, f"PBRelease{tag}")
            bpy.data.objects.remove(slot)

    lid_kind = "snap-fit lid" if POWER_BANK_LID_SNAP else "flat lid"
    print(f"POWER BANK: {POWER_BANK_WIDTH*10:.0f}x{POWER_BANK_HEIGHT*10:.0f}x"
          f"{POWER_BANK_DEPTH*10:.0f}mm bay (separate PowerBankBay object), {lid_kind}, "
          f"{POWER_BANK_CABLE_W*10:.0f}x{POWER_BANK_CABLE_H*10:.0f}mm cable hole"
          + (f", {POWER_BANK_SWITCH_HOLE_W*10:.0f}x{POWER_BANK_SWITCH_HOLE_H*10:.0f}mm "
             f"switch feed on the {TOGGLE_SIDE.lower()}" if POWER_BANK_SWITCH_HOLE else ""))

    if POWER_BANK_LOGO_ENABLED:
        if not os.path.exists(POWER_BANK_LOGO_IMAGE):
            print(f"PB LOGO: image not found at {POWER_BANK_LOGO_IMAGE}")
        else:
            islands = _silhouette_islands(POWER_BANK_LOGO_IMAGE)
            if not islands:
                print("PB LOGO: could not extract a silhouette")
            else:
                cx, cy, pw, ph, width, height = _front_logo_size(
                    islands, POWER_BANK_LOGO_WIDTH)
                lid_w = POWER_BANK_WIDTH + 2 * POWER_BANK_LID_LIP
                lid_h = POWER_BANK_HEIGHT + 2 * POWER_BANK_LID_LIP
                avail_w = lid_w - 2 * POWER_BANK_LOGO_MARGIN
                avail_h = lid_h - 2 * POWER_BANK_LOGO_MARGIN
                if width > avail_w:
                    height *= avail_w / width
                    width = avail_w
                if height > avail_h:
                    width *= avail_h / height
                    height = avail_h
                z_mid = (pb_top + pb_bot) / 2
                outer_y = lid_y - POWER_BANK_LID_THICKNESS / 2
                _purge_standalone_logo("PowerBankLogo")
                pb_thick = _logo_cut_thickness(POWER_BANK_LOGO_DEPTH)
                logo, n_pts, n_holes, n_islands = _build_plaque(
                    islands,
                    lambda x, y: (
                        (cx - x) / pw * width,
                        (cy - y) / ph * height),
                    pb_thick,
                    "PowerBankLogo")
                if logo is None:
                    print("PB LOGO: logo build failed")
                else:
                    depth = _logo_plaque_depth(POWER_BANK_LOGO_DEPTH)
                    logo.rotation_euler[0] = -math.pi / 2
                    if _logo_plaque_mode():
                        off = _logo_glue_offset()
                        logo.location = (
                            pb_cx,
                            outer_y - off - POWER_BANK_LOGO_DEPTH / 2,
                            z_mid)
                        bpy.context.view_layer.objects.active = logo
                        logo.select_set(True)
                        bpy.ops.object.transform_apply(
                            location=True, rotation=True, scale=True)
                        _assign_engrave_color(logo)
                        _parent_keep(logo, pb_lid)
                        print(f"PB LOGO: {width*10:.1f} x {height*10:.1f}mm plaque on "
                              f"PowerBankLid, {n_islands} islands, {n_holes} holes, "
                              f"{n_pts} pts")
                    else:
                        logo.location = (
                            pb_cx,
                            _y_face_cutter_center_y(
                                outer_y, depth, inward_increasing_y=True),
                            z_mid)
                        bpy.context.view_layer.objects.active = logo
                        logo.select_set(True)
                        bpy.ops.object.transform_apply(
                            location=True, rotation=True, scale=True)
                        if _engrave_cutter_into(
                                pb_lid, logo, "PBLogoEngrave", solver='MANIFOLD'):
                            print(f"PB LOGO: {width*10:.1f} x {height*10:.1f}mm engraved, "
                                  f"{n_islands} islands, depth={depth*10:.2f}mm")
                        else:
                            print("PB LOGO: engrave failed")

# === PICO RECESS dimensions (used on PCB only) ===
# The real base board has no hole here - the Pico sits on socket headers on top
PICO_RECESS_ENABLED = False
PICO_RECESS_LENGTH = 5.1      # 51mm vertical (Y)
PICO_RECESS_WIDTH = 2.1       # 21mm horizontal (X)

# === TOGGLE BUTTON CUTOUT ===
if TOGGLE_ENABLED:
    toggle_z = BOX_FLOOR + TOGGLE_Z_OFFSET + TOGGLE_HEIGHT/2
    
    if TOGGLE_SIDE == 'LEFT':
        toggle_wall_x = -BOX_LENGTH/2
    else:
        toggle_wall_x = BOX_LENGTH/2
    
    bpy.ops.mesh.primitive_cube_add(size=2, location=(toggle_wall_x, TOGGLE_X_OFFSET, toggle_z))
    toggle_cut = bpy.context.object
    toggle_cut.dimensions = (BOX_WALL * 3, TOGGLE_WIDTH, TOGGLE_HEIGHT)
    bpy.ops.object.transform_apply(scale=True)
    
    box.modifiers.new("Toggle", 'BOOLEAN').operation = 'DIFFERENCE'
    box.modifiers["Toggle"].object = toggle_cut
    box.modifiers["Toggle"].solver = 'EXACT'
    bpy.context.view_layer.objects.active = box
    bpy.ops.object.modifier_apply(modifier="Toggle")
    bpy.data.objects.remove(toggle_cut)

# === VOLUME KNOB CUTOUT (side wall) ===
if VOLUME_KNOB_ENABLED:
    if VOLUME_KNOB_SIDE == 'LEFT':
        knob_x = -BOX_LENGTH/2
    else:
        knob_x = BOX_LENGTH/2
    knob_y = VOLUME_KNOB_Y_OFFSET  # Position along width (front-back)
    knob_z = BOX_FLOOR + VOLUME_KNOB_Z_OFFSET
    
    bpy.ops.mesh.primitive_cylinder_add(
        radius=VOLUME_KNOB_DIAMETER/2,
        depth=BOX_WALL * 3,
        vertices=24,
        location=(knob_x, knob_y, knob_z)
    )
    knob_cut = bpy.context.object
    knob_cut.rotation_euler[1] = 1.5708
    bpy.ops.object.transform_apply(rotation=True)
    
    bpy.context.view_layer.objects.active = box
    mod = box.modifiers.new("VolumeKnob", 'BOOLEAN')
    mod.operation = 'DIFFERENCE'
    mod.object = knob_cut
    mod.solver = 'EXACT'
    bpy.ops.object.modifier_apply(modifier="VolumeKnob")
    bpy.data.objects.remove(knob_cut)

def _cut_front_hole(name, x, y, z, radius):
    """Through-hole on the +Y front wall (y arg unused; kept for call-site clarity)."""
    wall_y = BOX_WIDTH / 2 - BOX_WALL / 2
    bpy.ops.mesh.primitive_cylinder_add(
        radius=radius,
        depth=BOX_WALL * 3,
        vertices=32,
        location=(x, wall_y, z)
    )
    cutter = bpy.context.object
    cutter.rotation_euler[0] = math.pi / 2
    bpy.ops.object.transform_apply(rotation=True)
    _boolean_cut(box, cutter, name)
    bpy.data.objects.remove(cutter)


# === SPEAKER CUTOUTS (front wall, left and right) ===
if SPEAKERS_ENABLED:
    speaker_y = BOX_WIDTH / 2
    speaker_z = BOX_FLOOR + SPEAKER_Z_OFFSET
    screw_half = SPEAKER_SCREW_SPACING / 2

    for i, side in enumerate((-1, 1)):
        speaker_x = side * (BOX_LENGTH / 2 - SPEAKER_EDGE_INSET)
        _cut_front_hole(f"Speaker{i}", speaker_x, speaker_y, speaker_z, SPEAKER_BODY_DIA / 2)
        for j, (dx, dz) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
            _cut_front_hole(
                f"Spk{i}S{j}",
                speaker_x + dx * screw_half,
                speaker_y,
                speaker_z + dz * screw_half,
                SPEAKER_SCREW_DIA / 2)
        print(f"SPEAKER {i}: {SPEAKER_BODY_DIA*10:.1f}mm through-hole + 4x "
              f"{SPEAKER_SCREW_DIA*10:.1f}mm screws at "
              f"x={speaker_x*10:.1f}mm, z={speaker_z*10:.1f}mm")

# === LID ===
lid_z = BOX_HEIGHT + LID_GAP
bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, lid_z))
lid = bpy.context.object
lid.dimensions = (BOX_LENGTH, BOX_WIDTH, LID_THICKNESS)
bpy.ops.object.transform_apply(scale=True)
lid.name = "BoxBaseLid"

# Round the lid corners
if BOX_CORNER_RADIUS > 0:
    bevel = lid.modifiers.new("Bevel", 'BEVEL')
    bevel.width = BOX_CORNER_RADIUS
    bevel.segments = 8
    bevel.limit_method = 'ANGLE'
    bevel.angle_limit = 1.0472  # 60 degrees
    bpy.ops.object.modifier_apply(modifier="Bevel")

lid_underside = lid_z - LID_THICKNESS / 2
lid_top = lid_z + LID_THICKNESS / 2

if LID_MOUNT_ENABLED and LID_CORNER_SCREW_HOLES:
    sites = lid_mount_sites or [
        _support_pole_plan_center(sx, sy, POST_WIDTH, POST_DEPTH, inner_x, inner_y)
        for sx, sy in _CORNER_POST_ORDER]
    _cut_boxbaselid_screw_holes(
        lid, sites, lid_z, lid_top, LID_SCREW_CLEAR_DIA,
        LID_SCREW_COUNTERSINK, LID_SCREW_COUNTERSINK_DIA, LID_SCREW_COUNTERSINK_DEPTH)

# Underside perimeter ribs — 2.0mm, kept off keypad / OLED / Pico / snaps
if LID_RIB_ENABLED:
    rib_z = lid_underside - LID_RIB_HEIGHT / 2
    hx = BOX_LENGTH / 2 - LID_RIB_INSET
    hy = BOX_WIDTH / 2 - LID_RIB_INSET
    span_x = BOX_LENGTH - 2 * LID_RIB_INSET
    span_y = BOX_WIDTH - 2 * LID_RIB_INSET
    snap_gap = SNAP_TAB_WIDTH + 0.55 if LID_WALL_SNAP else 0.35
    pcb_cx = GRID_CENTER_X - BUTTON_OFFSET_X
    keepouts = [(
        pcb_cx - KEYPAD_LENGTH / 2 - LID_RIB_KEEP,
        pcb_cx + KEYPAD_LENGTH / 2 + LID_RIB_KEEP,
        GRID_CENTER_Y - KEYPAD_WIDTH / 2 - LID_RIB_KEEP,
        GRID_CENTER_Y + KEYPAD_WIDTH / 2 + LID_RIB_KEEP,
        "keypad")]
    if OLED_ENABLED:
        pcb_left = pcb_cx - KEYPAD_LENGTH / 2
        oled_cx = pcb_left - OLED_PAD_GAP - OLED_BOARD_WIDTH / 2
        oled_x0 = oled_cx - OLED_BOARD_WIDTH / 2 - LID_RIB_KEEP
        oled_x1 = oled_cx + OLED_BOARD_WIDTH / 2 + LID_RIB_KEEP
        oled_hy = OLED_BOARD_HEIGHT / 2 + LID_RIB_KEEP
        keepouts.append((oled_x0, oled_x1, -oled_hy, oled_hy, "OLED"))

    def _rib_hits(xmin, xmax, ymin, ymax):
        hits = []
        for k in keepouts:
            if _xy_overlap((xmin, xmax, ymin, ymax), k[:4]):
                hits.append(k[4])
        return hits

    def _place_rib(name, cx, cy, dx, dy):
        xmin, xmax = cx - dx / 2, cx + dx / 2
        ymin, ymax = cy - dy / 2, cy + dy / 2
        hits = _rib_hits(xmin, xmax, ymin, ymax)
        if hits:
            return hits
        bpy.ops.mesh.primitive_cube_add(size=2, location=(cx, cy, rib_z))
        rib = bpy.context.object
        rib.dimensions = (dx, dy, LID_RIB_HEIGHT)
        _apply_transform(rib)
        _boolean_union(lid, rib, name)
        bpy.data.objects.remove(rib)
        lid_rib_boxes.append((xmin, xmax, ymin, ymax))
        return []

    proposed = [
        ("LidRib0", 0.0, hy, span_x - 2 * snap_gap, LID_RIB_WIDTH),
        ("LidRib1", 0.0, -hy, span_x - 2 * snap_gap, LID_RIB_WIDTH),
        ("LidRib2", hx, 0.0, LID_RIB_WIDTH, span_y - 2 * snap_gap),
        ("LidRib3", -hx, 0.0, LID_RIB_WIDTH, span_y - 2 * snap_gap),
    ]
    # Split the left perimeter rib around the OLED instead of running through it
    left = proposed[3]
    proposed = proposed[:3]
    left_cx, left_dx = left[1], left[3]
    left_half = (span_y - 2 * snap_gap) / 2
    oled_keep = next((k for k in keepouts if k[4] == "OLED"), None)
    if oled_keep:
        y_lo = -left_half
        y_hi = left_half
        gap0, gap1 = oled_keep[2], oled_keep[3]
        segs = []
        if gap0 - y_lo > 0.8:
            cy = (y_lo + gap0) / 2
            segs.append((left_cx, cy, left_dx, gap0 - y_lo))
        if y_hi - gap1 > 0.8:
            cy = (gap1 + y_hi) / 2
            segs.append((left_cx, cy, left_dx, y_hi - gap1))
        for i, (cx, cy, dx, dy) in enumerate(segs):
            proposed.append((f"LidRib3{i}", cx, cy, dx, dy))
    else:
        proposed.append(left)

    # OLED-half cross ribs, in front of / behind the keypad (not on the PCB)
    cross_y = KEYPAD_WIDTH / 2 + 0.80
    cross_x1 = pcb_cx - KEYPAD_LENGTH / 2 - LID_RIB_KEEP
    cross_len = max(cross_x1 - (-hx), 0.0)
    if cross_len > 1.20:
        cross_cx = -hx + cross_len / 2
        proposed.append(("LidRibXF", cross_cx, cross_y, cross_len, LID_RIB_WIDTH))
        proposed.append(("LidRibXB", cross_cx, -cross_y, cross_len, LID_RIB_WIDTH))

    for name, cx, cy, dx, dy in proposed:
        if dx < 0.8 or dy < 0.8:
            continue
        hits = _place_rib(name, cx, cy, dx, dy)
        if hits:
            _warn(f"lid rib {name} skipped, overlaps {', '.join(hits)}")

# === LID SNAPS (no poles, no alignment pins) ===
if LID_WALL_SNAP:
    z_bottom = lid_underside - LID_SNAP_TAB_LENGTH
    catch_face_y = inner_y - LID_SNAP_CATCH_INTO
    catch_z = BOX_HEIGHT - LID_SNAP_CATCH_H / 2
    lid_clr = LID_SNAP_CLEARANCE
    for i, (sx, sy) in enumerate(lid_snap_corners, start=1):
        side = "FRONT" if sy > 0 else "BACK"
        tab_x = sx * (inner_x - LID_SNAP_CATCH_ALONG / 2)
        catch_y = sy * (inner_y - LID_SNAP_CATCH_INTO / 2)
        lid_snap_sites.append((tab_x, catch_y))

        bpy.ops.mesh.primitive_cube_add(size=2, location=(
            tab_x, catch_y, catch_z))
        catch = bpy.context.object
        catch.dimensions = (
            LID_SNAP_CATCH_ALONG, LID_SNAP_CATCH_INTO, LID_SNAP_CATCH_H)
        _apply_transform(catch)
        _boolean_union(box, catch, f"LidCatch{i}")
        bpy.data.objects.remove(catch)

        tab = _make_snap_tab(
            f"LidSnapTab_{i}",
            thickness=LID_SNAP_TAB_THICKNESS,
            length=LID_SNAP_TAB_LENGTH)
        _place_on_y_wall(tab, side, tab_x, z_bottom, -catch_face_y, catch_face_y)
        _boolean_union(lid, tab, f"LidSnap{i}")
        bpy.data.objects.remove(tab)

        wall_y = catch_face_y if side == "FRONT" else -catch_face_y
        into = 1.0 if side == "FRONT" else -1.0
        pocket_d = SNAP_HOOK_DEPTH + lid_clr + 0.10
        remain = LID_SNAP_CATCH_INTO - pocket_d
        if remain < 0.12:
            _warn(f"lid snap pocket {i} leaves only {remain*10:.1f}mm of catch wall")
        bpy.ops.mesh.primitive_cube_add(size=2, location=(
            tab_x,
            wall_y + into * pocket_d / 2,
            z_bottom + SNAP_LEAD_IN + (SNAP_ENGAGE_DEPTH + lid_clr) / 2))
        pocket = bpy.context.object
        pocket.dimensions = (
            SNAP_TAB_WIDTH + 2 * lid_clr,
            pocket_d,
            SNAP_ENGAGE_DEPTH + lid_clr + SNAP_LEAD_IN + 0.08)
        _apply_transform(pocket)
        _boolean_cut(box, pocket, f"LidSnapPocket{i}")
        bpy.data.objects.remove(pocket)

        bpy.ops.mesh.primitive_cube_add(size=2, location=(
            tab_x,
            wall_y + into * SNAP_LEAD_IN / 2,
            BOX_HEIGHT))
        chamfer = bpy.context.object
        chamfer.dimensions = (
            SNAP_TAB_WIDTH + 2 * lid_clr,
            SNAP_LEAD_IN * 1.6,
            SNAP_LEAD_IN * 1.6)
        chamfer.rotation_euler = (math.radians(45.0) * into, 0.0, 0.0)
        _apply_transform(chamfer)
        _boolean_cut(box, chamfer, f"LidSnapLead{i}")
        bpy.data.objects.remove(chamfer)

    print("LID: 4 snap tabs on the lid, short clip housings on the rim, no poles")

# Front logos last on BoxBase; shelf ledges after (same ordering rule).
if front_logo_jobs and not _logo_plaque_mode():
    _install_front_logos()
_install_shelf_wall_ledges()

# Lid grid / OLED / rainbow: after PicoBumpFuse (see end of pico section).

# === PICO RGB KEYPAD BASE ===
# Dimensions: 101mm x 60mm x 13mm assembled (PCB + keys)
# Position PCB so buttons align with grid holes
pcb_x = GRID_CENTER_X - BUTTON_OFFSET_X
pcb_y = GRID_CENTER_Y
pcb_z = KEYPAD_PCB_TOP_Z - PCB_THICKNESS / 2

bpy.ops.mesh.primitive_cube_add(size=2, location=(pcb_x, pcb_y, pcb_z))
pcb = bpy.context.object
pcb.dimensions = (KEYPAD_LENGTH, KEYPAD_WIDTH, PCB_THICKNESS)
bpy.ops.object.transform_apply(scale=True)
pcb.name = "PicoRGBKeypad_PCB"

# Cut Pico recess on PCB (same dimensions as floor cutout)
if PICO_RECESS_ENABLED:
    pico_cut_x = PICO_CENTER_X
    pico_cut_y = 0
    
    bpy.ops.mesh.primitive_cube_add(size=2, location=(pico_cut_x, pico_cut_y, pcb_z))
    pico_cut = bpy.context.object
    pico_cut.dimensions = (PICO_RECESS_WIDTH, PICO_RECESS_LENGTH, PCB_THICKNESS + 0.2)
    bpy.ops.object.transform_apply(scale=True)
    
    pcb.modifiers.new("PicoCut", 'BOOLEAN').operation = 'DIFFERENCE'
    pcb.modifiers["PicoCut"].object = pico_cut
    pcb.modifiers["PicoCut"].solver = 'EXACT'
    bpy.context.view_layer.objects.active = pcb
    bpy.ops.object.modifier_apply(modifier="PicoCut")
    bpy.data.objects.remove(pico_cut)

# 4x4 silicone buttons on the PCB. Same centers as the lid openings.
BUTTON_HEIGHT = KEYPAD_HEIGHT - PCB_THICKNESS  # keys sit on the PCB, stack is 13mm
button_size_scene = _mm_to_scene(BUTTON_SIZE)

button_parts = [pcb]

for row in range(ROWS):
    for col in range(COLUMNS):
        btn_x = GRID_CENTER_X + _mm_to_scene(_RGB_AXIS_MM[col])
        btn_y = GRID_CENTER_Y + _mm_to_scene(_RGB_AXIS_MM[row])
        btn_z = pcb_z + PCB_THICKNESS/2 + BUTTON_HEIGHT/2
        
        bpy.ops.mesh.primitive_cube_add(size=2, location=(btn_x, btn_y, btn_z))
        btn = bpy.context.object
        btn.dimensions = (button_size_scene, button_size_scene, BUTTON_HEIGHT)
        bpy.ops.object.transform_apply(scale=True)
        btn.name = f"Button_{row}_{col}"
        button_parts.append(btn)

# Socket headers in the Pico landing area, plus the broken-out pin rows
if KEYPAD_HEADERS_ENABLED:
    header_length = HEADER_PIN_COUNT * HEADER_PIN_PITCH
    header_z = KEYPAD_PCB_TOP_Z + HEADER_HEIGHT/2
    
    header_rows = [(HEADER_ROW_SPACING, "Socket")]
    if BREAKOUT_HEADERS_ENABLED:
        header_rows.append((BREAKOUT_ROW_SPACING, "Breakout"))
    
    for row_spacing, row_name in header_rows:
        for side, name in ((-1, "L"), (1, "R")):
            header_x = PICO_CENTER_X + side * row_spacing/2
            
            bpy.ops.mesh.primitive_cube_add(size=2, location=(header_x, PICO_CENTER_Y, header_z))
            header = bpy.context.object
            header.dimensions = (HEADER_BODY_WIDTH, header_length, HEADER_HEIGHT)
            bpy.ops.object.transform_apply(scale=True)
            header.name = f"{row_name}Header_{name}"
            button_parts.append(header)

# Join all parts into one object
bpy.ops.object.select_all(action='DESELECT')
for part in button_parts:
    part.select_set(True)
bpy.context.view_layer.objects.active = pcb
bpy.ops.object.join()
pcb.name = "PicoRGBKeypad"

# === RASPBERRY PI PICO ===
# 51mm x 21mm board on the socket headers, USB end facing the back wall
if PICO_ENABLED:
    pico = None
    # Board origin is at the centre of the 1mm PCB slab
    pico_origin_z = PICO_PCB_BOTTOM_Z + PICO_PCB_THICKNESS/2
    
    if os.path.exists(PICO_MODEL_PATH):
        with bpy.data.libraries.load(PICO_MODEL_PATH, link=False) as (data_from, data_to):
            if PICO_MODEL_OBJECT in data_from.objects:
                data_to.objects = [PICO_MODEL_OBJECT]
            else:
                data_to.objects = list(data_from.objects)
        
        imported = [o for o in data_to.objects if o is not None and o.type == 'MESH']
        for o in imported:
            bpy.context.collection.objects.link(o)
        
        if imported:
            bpy.ops.object.select_all(action='DESELECT')
            for o in imported:
                o.select_set(True)
            bpy.context.view_layer.objects.active = imported[0]
            if len(imported) > 1:
                bpy.ops.object.join()
            pico = bpy.context.view_layer.objects.active
            
            # Model is in metres with the USB at +Y; flip it to face the back wall
            pico.scale = (PICO_MODEL_SCALE, PICO_MODEL_SCALE, PICO_MODEL_SCALE)
            pico.rotation_euler = (0, 0, math.pi)
            pico.location = (PICO_CENTER_X, PICO_CENTER_Y, pico_origin_z)
            bpy.ops.object.transform_apply(scale=True, rotation=True)
    else:
        print(f"Pico model not found at {PICO_MODEL_PATH} - using placeholder block")
    
    if pico is None:
        bpy.ops.mesh.primitive_cube_add(size=2, location=(PICO_CENTER_X, PICO_CENTER_Y, pico_origin_z))
        pico_board = bpy.context.object
        pico_board.dimensions = (PICO_WIDTH, PICO_LENGTH, PICO_PCB_THICKNESS)
        bpy.ops.object.transform_apply(scale=True)
        pico_board.name = "Pico_Board"
        
        pico_usb_height = PICO_THICKNESS - PICO_PCB_THICKNESS
        pico_usb_y = PICO_CENTER_Y - PICO_LENGTH/2 - PICO_USB_OVERHANG + PICO_USB_DEPTH/2
        pico_usb_z = PICO_PCB_TOP_Z + pico_usb_height/2
        
        bpy.ops.mesh.primitive_cube_add(size=2, location=(PICO_CENTER_X, pico_usb_y, pico_usb_z))
        pico_usb = bpy.context.object
        pico_usb.dimensions = (PICO_USB_WIDTH, PICO_USB_DEPTH, pico_usb_height)
        bpy.ops.object.transform_apply(scale=True)
        pico_usb.name = "Pico_USB"
        
        bpy.ops.object.select_all(action='DESELECT')
        pico_board.select_set(True)
        pico_usb.select_set(True)
        bpy.context.view_layer.objects.active = pico_board
        bpy.ops.object.join()
        pico = pico_board
    
    pico.name = "Pico"

# === PICO BUMP (integrated into BoxBaseLid or separate PicoCover) ===
# The Pico and its headers stand above the lid, so the lid gets an opening
# and a raised shell over it (fused into BoxBaseLid by default).
lid_underside = lid_z - LID_THICKNESS/2
lid_top = lid_z + LID_THICKNESS/2
pico_bump_outer_min_y = None

if LID_BUMP_ENABLED and PICO_ENABLED and pico is not None:
    pts = [pico.matrix_world @ v.co for v in pico.data.vertices]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    
    # The headers cross the lid plane too, so the opening has to clear them
    if KEYPAD_HEADERS_ENABLED:
        widest_row = BREAKOUT_ROW_SPACING if BREAKOUT_HEADERS_ENABLED else HEADER_ROW_SPACING
        row_half_x = widest_row/2 + HEADER_BODY_WIDTH/2
        row_half_y = HEADER_PIN_COUNT * HEADER_PIN_PITCH / 2
        xs += [PICO_CENTER_X - row_half_x, PICO_CENTER_X + row_half_x]
        ys += [PICO_CENTER_Y - row_half_y, PICO_CENTER_Y + row_half_y]
    
    # Grow the cover away from the keypad. The grid side keeps the 3 mm margin.
    if PICO_GRID_OFFSET >= 0:
        inner_min_x = min(xs) - LID_BUMP_MARGIN
        inner_max_x = max(xs) + LID_BUMP_MARGIN + LID_BUMP_EXTRA_WIDTH
    else:
        inner_min_x = min(xs) - LID_BUMP_MARGIN - LID_BUMP_EXTRA_WIDTH
        inner_max_x = max(xs) + LID_BUMP_MARGIN
    inner_min_y = min(ys) - LID_BUMP_MARGIN
    inner_max_y = max(ys) + LID_BUMP_MARGIN
    inner_top_z = max(zs) + LID_BUMP_CLEARANCE
    cover_bounds = (inner_min_x, inner_max_x, inner_min_y, inner_max_y, inner_top_z)
    
    outer_min_x = inner_min_x - LID_BUMP_WALL
    outer_max_x = inner_max_x + LID_BUMP_WALL
    pico_bump_outer_min_y = inner_min_y - LID_BUMP_WALL
    outer_min_y = inner_min_y - LID_BUMP_WALL
    outer_max_y = inner_max_y + LID_BUMP_WALL
    outer_top_z = inner_top_z + LID_BUMP_WALL
    
    # Hole through the lid
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        (inner_min_x + inner_max_x)/2,
        (inner_min_y + inner_max_y)/2,
        lid_z))
    lid_hole = bpy.context.object
    lid_hole.dimensions = (inner_max_x - inner_min_x,
                           inner_max_y - inner_min_y,
                           LID_THICKNESS * 3)
    bpy.ops.object.transform_apply(scale=True)
    
    bpy.context.view_layer.objects.active = lid
    mod = lid.modifiers.new("PicoHole", 'BOOLEAN')
    mod.operation = 'DIFFERENCE'
    mod.object = lid_hole
    mod.solver = 'EXACT'
    bpy.ops.object.modifier_apply(modifier="PicoHole")
    bpy.data.objects.remove(lid_hole)
    
    # Cover shell sitting on the lid
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        (outer_min_x + outer_max_x)/2,
        (outer_min_y + outer_max_y)/2,
        (lid_top + outer_top_z)/2))
    cover = bpy.context.object
    cover.dimensions = (outer_max_x - outer_min_x,
                        outer_max_y - outer_min_y,
                        outer_top_z - lid_top)
    bpy.ops.object.transform_apply(scale=True)
    cover.name = "_PicoBumpShell"

    if PICO_COVER_LOGO_ENABLED and os.path.exists(PICO_COVER_LOGO_IMAGE):
        islands = _silhouette_islands(
            PICO_COVER_LOGO_IMAGE, min_island=ENGRAVE_TEXT_MIN_ISLAND)
        if islands:
            all_x = [p[0] for outer, _holes in islands for p in outer]
            all_y = [p[1] for outer, _holes in islands for p in outer]
            minx, maxx = min(all_x), max(all_x)
            miny, maxy = min(all_y), max(all_y)
            pw = max(maxx - minx, 1e-6)
            ph = max(maxy - miny, 1e-6)
            cx_p = (minx + maxx) / 2
            cy_p = (miny + maxy) / 2

            avail_w = (outer_max_x - outer_min_x) - 2 * PICO_COVER_LOGO_MARGIN
            avail_h = (outer_max_y - outer_min_y) - 2 * PICO_COVER_LOGO_MARGIN
            width = max(0.40, avail_w)
            height = width * (ph / pw)
            if height > avail_h:
                height = avail_h
                width = height * (pw / ph)
            if PICO_COVER_LOGO_WIDTH is not None:
                width = min(width, PICO_COVER_LOGO_WIDTH)
                height = width * (ph / pw)

            cover_cx = (outer_min_x + outer_max_x) / 2
            cover_cy = (outer_min_y + outer_max_y) / 2
            _purge_standalone_logo("PicoCoverLogo")
            if _logo_plaque_mode():
                pc_depth = PICO_COVER_LOGO_DEPTH
                pc_thick = PICO_COVER_LOGO_DEPTH
            else:
                pc_depth = PICO_COVER_LOGO_ENGRAVE_DEPTH_MM / 10.0
                pc_thick = pc_depth + LOGO_ENGRAVE_OVERLAP
            logo, n_pts, n_holes, n_islands = _build_plaque(
                islands,
                lambda x, y: ((cx_p - x) / pw * width + cover_cx,
                              (cy_p - y) / ph * height + cover_cy),
                pc_thick,
                "PicoCoverLogo",
                min_struct=ENGRAVE_MIN_STRUCT_TEXT)
            if logo is not None:
                depth = pc_depth
                bpy.context.view_layer.objects.active = logo
                logo.select_set(True)
                if _logo_plaque_mode():
                    logo.location.z = (
                        outer_top_z + _logo_glue_offset() + PICO_COVER_LOGO_DEPTH / 2)
                    bpy.ops.object.transform_apply(
                        location=True, rotation=True, scale=True)
                    v0 = len(cover.data.vertices)
                    _boolean_union(cover, logo, "PicoCoverLogoFuse", solver='MANIFOLD')
                    _remove_mesh_object(logo)
                    v1 = len(cover.data.vertices)
                    print(f"COVER LOGO: {width*10:.1f} x {height*10:.1f}mm on Pico bump, "
                          f"{n_islands} islands (+{v1 - v0} verts on shell)")
                else:
                    logo.location.z = _z_top_cutter_center_z(outer_top_z, depth)
                    bpy.ops.object.transform_apply(
                        location=True, rotation=True, scale=True)
                    if _engrave_cutter_into(
                            cover, logo, "PicoCoverLogoEngrave", solver='MANIFOLD'):
                        print(f"COVER LOGO: {width*10:.1f} x {height*10:.1f}mm engraved "
                              f"on Pico bump, {n_islands} islands, "
                              f"depth={depth*10:.2f}mm")
                    else:
                        print("COVER LOGO: engrave failed")
            else:
                print("COVER LOGO: logo build failed")
        else:
            print("COVER LOGO: could not extract a silhouette")
    elif PICO_COVER_LOGO_ENABLED:
        print(f"COVER LOGO: image not found at {PICO_COVER_LOGO_IMAGE}")

    # USB slot on the solid shell first — keeps the inner cavity a clean rectangle.
    if LID_BUMP_USB:
        slot_z = PICO_PCB_TOP_Z + USB_HEIGHT / 2 + USB_Z_TRIM
        slot_height = USB_HEIGHT + USB_COVER_SLACK
        slot_width = USB_WIDTH + USB_COVER_SLACK
        wall_y = (outer_min_y + inner_min_y) / 2

        bpy.ops.mesh.primitive_cube_add(size=2, location=(
            PICO_CENTER_X, wall_y, slot_z))
        slot = bpy.context.object
        slot.dimensions = (slot_width, LID_BUMP_WALL + 0.06, slot_height)
        bpy.ops.object.transform_apply(scale=True)
        _boolean_cut(cover, slot, "PicoBumpUSB")
        bpy.data.objects.remove(slot)

        cover_usb_box = (
            PICO_CENTER_X - slot_width / 2, PICO_CENTER_X + slot_width / 2,
            outer_min_y, inner_min_y,
            slot_z - slot_height / 2, slot_z + slot_height / 2)

        if USB_COVER_CHAMFER > 0:
            ch = USB_COVER_CHAMFER
            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                PICO_CENTER_X, outer_min_y, slot_z))
            chamfer = bpy.context.object
            chamfer.dimensions = (slot_width + 0.04, ch * 1.6, slot_height + ch)
            chamfer.rotation_euler = (math.radians(45.0), 0.0, 0.0)
            _apply_transform(chamfer)
            _boolean_cut(cover, chamfer, "USBChamfer")
            bpy.data.objects.remove(chamfer)

    # Hollow it out, open at the bottom (vertical walls, sharp rect opening).
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        (inner_min_x + inner_max_x) / 2,
        (inner_min_y + inner_max_y) / 2,
        (lid_top + inner_top_z) / 2))
    cavity = bpy.context.object
    cavity.dimensions = (
        inner_max_x - inner_min_x,
        inner_max_y - inner_min_y,
        inner_top_z - lid_top + 0.04)
    bpy.ops.object.transform_apply(scale=True)
    _boolean_cut(cover, cavity, "PicoBumpCavity")
    bpy.data.objects.remove(cavity)
    _mesh_remove_doubles(cover)

    if LID_BUMP_CORNER_RADIUS > 0:
        bpy.context.view_layer.objects.active = cover
        bevel = cover.modifiers.new("Bevel", 'BEVEL')
        bevel.width = LID_BUMP_CORNER_RADIUS
        bevel.segments = 6
        bevel.limit_method = 'ANGLE'
        bevel.angle_limit = 1.0472
        bpy.ops.object.modifier_apply(modifier="Bevel")

    if PICO_COVER_FUSE_TO_LID:
        _boolean_union(lid, cover, "PicoBumpFuse")
        bpy.data.objects.remove(cover)
        _mesh_remove_doubles(lid)
        print("PICO BUMP: fused into BoxBaseLid (bump + cover logo, no mount holes)")
    else:
        cover.name = "PicoCover"
        if PICO_COVER_SCREWS and PICO_COVER_SNAP:
            print("PICO COVER: PICO_COVER_SCREWS wins over PICO_COVER_SNAP")

    if not PICO_COVER_FUSE_TO_LID and PICO_COVER_SCREWS:
        mount_sites = _pico_cover_mount_sites(
            inner_min_x, inner_max_x, inner_min_y, inner_max_y,
            LID_BUMP_WALL, PICO_COVER_MOUNT_ALONG_FLANGE)
        _add_pico_lid_insert_pockets(
            lid, mount_sites, lid_top,
            PICO_COVER_INSERT_DIA, PICO_COVER_INSERT_DEPTH)
        _cut_pico_cover_screw_holes(
            cover, mount_sites, outer_top_z, LID_BUMP_WALL + 0.08,
            PICO_COVER_SCREW_CLEAR_DIA,
            PICO_COVER_SCREW_COUNTERSINK,
            PICO_COVER_SCREW_COUNTERSINK_DIA,
            PICO_COVER_SCREW_COUNTERSINK_DEPTH)
        print(
            "PICO COVER: 4x M3 — "
            f"{PICO_COVER_SCREW_CLEAR_DIA*10:.1f}mm holes in PicoCover, "
            f"{PICO_COVER_INSERT_DIA*10:.1f}x{PICO_COVER_INSERT_DEPTH*10:.1f}mm "
            "insert bores in BoxBaseLid (heat-set from top, no posts)")

    elif not PICO_COVER_FUSE_TO_LID and PICO_COVER_SNAP:
        tab_ys = (
            inner_min_y + SNAP_TAB_CORNER_INSET + SNAP_TAB_WIDTH / 2,
            inner_max_y - SNAP_TAB_CORNER_INSET - SNAP_TAB_WIDTH / 2,
        )
        tab_sites = [
            ("LEFT", tab_ys[0]),
            ("LEFT", tab_ys[1]),
            ("RIGHT", tab_ys[0]),
            ("RIGHT", tab_ys[1]),
        ]
        z_bottom = lid_top - SNAP_TAB_LENGTH
        recv_z = lid_underside
        pico_clr = PICO_SNAP_CLEARANCE

        for i, (side, ty) in enumerate(tab_sites, start=1):
            tab = _make_snap_tab(f"SnapTab_{i}")
            _place_on_pico_wall(tab, side, ty, z_bottom, inner_min_x, inner_max_x)
            _parent_keep(tab, cover)

            recv = _make_snap_receiver(f"SnapReceiver_{i}", pico_clr)
            _place_on_pico_wall(recv, side, ty, recv_z, inner_min_x, inner_max_x)
            _parent_keep(recv, lid)

            # Recess + lead-in in the lid so the hook clicks into a pocket
            wall_x = inner_max_x if side == "RIGHT" else inner_min_x
            into = 1.0 if side == "RIGHT" else -1.0
            pocket_d = SNAP_HOOK_DEPTH + pico_clr + 0.10
            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                wall_x + into * pocket_d / 2,
                ty,
                lid_top - (LID_THICKNESS - SNAP_ENGAGE_DEPTH) / 2))
            pocket = bpy.context.object
            pocket.dimensions = (
                pocket_d,
                SNAP_TAB_WIDTH + 2 * pico_clr,
                LID_THICKNESS - SNAP_ENGAGE_DEPTH + 0.04)
            _apply_transform(pocket)
            _boolean_cut(lid, pocket, f"SnapPocket{i}")
            bpy.data.objects.remove(pocket)

            # 45° lead-in on the receiving edge (top of the lid hole)
            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                wall_x + into * SNAP_LEAD_IN / 2,
                ty,
                lid_top))
            chamfer = bpy.context.object
            chamfer.dimensions = (
                SNAP_LEAD_IN * 1.6,
                SNAP_TAB_WIDTH + 2 * pico_clr,
                SNAP_LEAD_IN * 1.6)
            chamfer.rotation_euler = (0.0, math.radians(45.0) * into, 0.0)
            _apply_transform(chamfer)
            _boolean_cut(lid, chamfer, f"SnapLead{i}")
            bpy.data.objects.remove(chamfer)

        # Fingernail release under the two long sides of the cover
        cover_cy = (inner_min_y + inner_max_y) / 2
        for tag, wx in (("L", outer_min_x), ("R", outer_max_x)):
            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                wx, cover_cy, lid_top + SNAP_RELEASE_GAP / 2))
            slot = bpy.context.object
            slot.dimensions = (0.28, SNAP_RELEASE_WIDTH, SNAP_RELEASE_GAP + 0.05)
            _apply_transform(slot)
            _boolean_cut(cover, slot, f"Release{tag}")
            bpy.data.objects.remove(slot)

        # Alignment posts on the lid; sockets in the cover. Seats before the snaps.
        cover_cx = (inner_min_x + inner_max_x) / 2
        cover_cy = (inner_min_y + inner_max_y) / 2
        align_sites = [
            (inner_min_x, cover_cy, -1.0, 0.0),
            (inner_max_x, cover_cy, 1.0, 0.0),
            (cover_cx - 0.75, inner_max_y, 0.0, 1.0),
            (cover_cx + 0.75, inner_max_y, 0.0, 1.0),
        ]
        post_h = LID_THICKNESS + SNAP_ALIGN_HEIGHT
        post_z = lid_underside + post_h / 2
        stem = max(SNAP_ALIGN_DIA + 0.08, 0.28)
        stem_off = SNAP_ALIGN_DIA * 0.6
        wall_off = LID_BUMP_WALL / 2
        for i, (ax0, ay0, ox, oy) in enumerate(align_sites, start=1):
            ax = ax0 + ox * wall_off
            ay = ay0 + oy * wall_off
            bpy.ops.mesh.primitive_cylinder_add(
                radius=SNAP_ALIGN_DIA / 2, depth=post_h, vertices=16,
                location=(ax, ay, post_z))
            post = bpy.context.object
            post.name = f"AlignmentPost_{i}"
            _apply_transform(post)

            bpy.ops.mesh.primitive_cube_add(size=2, location=(
                ax + ox * stem_off, ay + oy * stem_off, lid_z))
            stem_obj = bpy.context.object
            stem_obj.dimensions = (
                stem if ox != 0.0 else SNAP_ALIGN_DIA,
                stem if oy != 0.0 else SNAP_ALIGN_DIA,
                LID_THICKNESS)
            _apply_transform(stem_obj)
            bpy.context.view_layer.objects.active = post
            mod = post.modifiers.new("Stem", 'BOOLEAN')
            mod.operation = 'UNION'
            mod.object = stem_obj
            mod.solver = 'EXACT'
            bpy.ops.object.modifier_apply(modifier="Stem")
            bpy.data.objects.remove(stem_obj)
            _parent_keep(post, lid)

            bpy.ops.mesh.primitive_cylinder_add(
                radius=SNAP_ALIGN_BOSS_DIA / 2,
                depth=SNAP_ALIGN_HEIGHT,
                vertices=16,
                location=(ax, ay, lid_top + SNAP_ALIGN_HEIGHT / 2))
            boss = bpy.context.object
            _apply_transform(boss)
            _boolean_union(cover, boss, f"AlignBoss{i}")
            bpy.data.objects.remove(boss)

            bpy.ops.mesh.primitive_cylinder_add(
                radius=SNAP_ALIGN_HOLE_DIA / 2,
                depth=SNAP_ALIGN_HEIGHT + 0.16, vertices=16,
                location=(ax, ay, lid_top + SNAP_ALIGN_HEIGHT / 2))
            sock = bpy.context.object
            _apply_transform(sock)
            _boolean_cut(cover, sock, f"AlignSock{i}")
            bpy.data.objects.remove(sock)

        print("PICO COVER: snap-fit — 4 internal tabs, 4 lid recesses, "
              f"4 alignment posts {SNAP_ALIGN_DIA*10:.1f}/{SNAP_ALIGN_HOLE_DIA*10:.1f}mm, "
              f"{PICO_SNAP_CLEARANCE*10:.2f}mm clearance")

# === GRID / OLED on BoxBaseLid (after PicoBumpFuse) ===
def _backup_top_panel(panel):
    """Keep the lid mesh from before the keypad booleans."""
    name = "BoxBaseLid_pre_grid"
    old = bpy.data.objects.get(name)
    if old is not None:
        _remove_mesh_object(old)
    backup = panel.copy()
    backup.data = panel.data.copy()
    backup.name = name
    col = bpy.data.collections.get("Backup")
    if col is None:
        col = bpy.data.collections.new("Backup")
        bpy.context.scene.collection.children.link(col)
    col.objects.link(backup)
    backup.hide_set(True)
    backup.hide_render = True
    print(f"LID GRID: backed up {panel.name} as {name} before openings")
    return backup


def _verify_rgb_openings(cutters):
    """Check cutter size and centers against the paper-template coordinates."""
    if len(cutters) != ROWS * COLUMNS:
        raise RuntimeError(f"RGB grid cut {len(cutters)} openings, expected 16")
    # Blender stores coordinates as 32-bit floats; 0.001 mm is far below print resolution.
    tol_mm = 1e-3
    opening = OPENING_SIZE
    for (col, row), (x_mm, y_mm, size_mm) in cutters:
        want_x = _RGB_AXIS_MM[col]
        want_y = _RGB_AXIS_MM[row]
        if abs(x_mm - want_x) > tol_mm or abs(y_mm - want_y) > tol_mm:
            raise RuntimeError(
                f"opening r{row}c{col} at ({x_mm}, {y_mm}) mm, "
                f"expected ({want_x}, {want_y})")
        if abs(size_mm - opening) > tol_mm:
            raise RuntimeError(f"opening size {size_mm} mm != {opening}")
    xs = sorted({round(x, 3) for _rc, (x, _y, _s) in cutters})
    ys = sorted({round(y, 3) for _rc, (_x, y, _s) in cutters})
    expected = [-22.5, -7.5, 7.5, 22.5]
    if (len(xs) != 4 or len(ys) != 4
            or any(abs(a - b) > tol_mm for a, b in zip(xs, expected))
            or any(abs(a - b) > tol_mm for a, b in zip(ys, expected))):
        raise RuntimeError(f"RGB axis check failed: X {xs} Y {ys}")
    button_span = (COLUMNS - 1) * PITCH + BUTTON_SIZE
    opening_span = (COLUMNS - 1) * PITCH + OPENING_SIZE
    print(
        f"LID GRID: {ROWS * COLUMNS} openings {OPENING_SIZE:.1f} mm, "
        f"pitch {PITCH:.1f} mm, centers X=Y={xs} mm")
    print(
        f"LID GRID: button grid {button_span:.1f} x {button_span:.1f} mm, "
        f"opening grid {opening_span:.1f} x {opening_span:.1f} mm, "
        f"center ({GRID_CENTER[0]:.2f}, {GRID_CENTER[1]:.2f}) mm")


if GRID_ENABLED:
    _backup_top_panel(lid)
    measured = []
    for r in range(ROWS):
        for c in range(COLUMNS):
            x_mm = _RGB_AXIS_MM[c]
            y_mm = _RGB_AXIS_MM[r]
            x = GRID_CENTER_X + _mm_to_scene(x_mm)
            y = GRID_CENTER_Y + _mm_to_scene(y_mm)
            bpy.ops.mesh.primitive_cube_add(size=2, location=(x, y, lid_z))
            cut = bpy.context.object
            cut.dimensions = (
                GRID_HOLE_SIZE, GRID_HOLE_SIZE, LID_THICKNESS * 3)
            rel_x_mm = (cut.location.x - GRID_CENTER_X) * 10.0
            rel_y_mm = (cut.location.y - GRID_CENTER_Y) * 10.0
            _apply_transform(cut)
            size_mm = cut.dimensions.x * 10.0
            measured.append(((c, r), (rel_x_mm, rel_y_mm, size_mm)))
            _boolean_cut(lid, cut, f"Grid{r}_{c}")
            _remove_mesh_object(cut)
    _verify_rgb_openings(measured)

def _rainbow_keys_flat_rect():
    """Wide flat band beside the keypad (not over holes); trim only at Pico/OLED edges."""
    grid_half_y = ((ROWS - 1) / 2) * spacing + GRID_HOLE_SIZE / 2
    gap = RAINBOW_KEYS_GAP
    edge = RAINBOW_KEYS_EDGE
    lid_x0 = -BOX_LENGTH / 2 + edge
    lid_x1 = BOX_LENGTH / 2 - edge
    lid_y0 = -BOX_WIDTH / 2 + edge
    lid_y1 = BOX_WIDTH / 2 - edge
    gy0, gy1 = GRID_CENTER_Y - grid_half_y, GRID_CENTER_Y + grid_half_y

    def _clip_pico_x(rx0, rx1, ry0, ry1):
        if cover_bounds is None:
            return rx0, rx1
        px0, px1, py0, py1, _ = cover_bounds
        px0 -= LID_BUMP_WALL + gap
        py0 -= LID_BUMP_WALL + gap
        py1 += LID_BUMP_WALL + gap
        if ry1 <= py0 or ry0 >= py1:
            return rx0, rx1
        return rx0, min(rx1, px0)

    def _clip_oled_x(rx0, rx1, ry0, ry1):
        if not OLED_ENABLED:
            return rx0, rx1
        pcb_left = (GRID_CENTER_X - BUTTON_OFFSET_X) - KEYPAD_LENGTH / 2
        oled_cx = pcb_left - OLED_PAD_GAP - OLED_BOARD_WIDTH / 2
        ox0 = oled_cx - OLED_WINDOW_WIDTH / 2 - gap
        ox1 = oled_cx + OLED_WINDOW_WIDTH / 2 + gap
        oled_cy = 0.0
        oy0 = oled_cy - OLED_WINDOW_HEIGHT / 2 - gap
        oy1 = oled_cy + OLED_WINDOW_HEIGHT / 2 + gap
        if ry1 <= oy0 or ry0 >= oy1:
            return rx0, rx1
        if ox1 <= rx1:
            rx0 = max(rx0, ox1)
        return rx0, rx1

    strips = (
        (lid_y0, gy0 - gap),          # below keypad (original)
        (gy1 + gap, lid_y1),          # front strip if back is tight
    )
    for ry0, ry1 in strips:
        if pico_bump_outer_min_y is not None and ry0 < pico_bump_outer_min_y:
            ry1 = min(ry1, pico_bump_outer_min_y - gap)
        rx0, rx1 = lid_x0, lid_x1
        rx0, rx1 = _clip_pico_x(rx0, rx1, ry0, ry1)
        rx0, rx1 = _clip_oled_x(rx0, rx1, ry0, ry1)
        w, h = rx1 - rx0, ry1 - ry0
        if w >= 0.40 and h >= 0.40:
            return GRID_CENTER_X, (ry0 + ry1) / 2, w, h, rx0, rx1
    ry1 = gy0 - gap
    return GRID_CENTER_X, (lid_y0 + ry1) / 2, lid_x1 - lid_x0, max(0.40, ry1 - lid_y0), lid_x0, lid_x1


if RAINBOW_KEYS_ENABLED and keys_islands:
    cx, cy, pw, ph, _rw, _rh = _front_logo_size(keys_islands, 1.0)
    dest_x, dest_y, avail_w, avail_h, rx0, rx1 = _rainbow_keys_flat_rect()
    width = avail_w
    height = width * (ph / pw)
    if height > avail_h:
        height = avail_h
        width = height * (pw / ph)
    if RAINBOW_KEYS_WIDTH is not None:
        width = min(width, RAINBOW_KEYS_WIDTH)
        height = width * (ph / pw)
    half_w = width / 2
    dest_x = max(rx0 + half_w, min(dest_x, rx1 - half_w))
    lid_top = lid_z + LID_THICKNESS / 2
    _purge_standalone_logo("RainbowKeys")
    rk_depth_mm = (RAINBOW_KEYS_ENGRAVE_DEPTH_MM
                   if RAINBOW_KEYS_ENGRAVE_DEPTH_MM is not None
                   else LOGO_ENGRAVE_DEPTH_MM)
    rk_depth = rk_depth_mm / 10.0
    rk_thick = rk_depth + LOGO_ENGRAVE_OVERLAP
    parts, n_pts, n_holes, n_islands = _build_plaque(
        keys_islands,
        lambda x, y: ((cx - x) / pw * width + dest_x, (cy - y) / ph * height + dest_y),
        rk_thick,
        "RainbowKeys",
        min_struct=ENGRAVE_MIN_STRUCT_TEXT,
        join=False)
    if parts:
        depth = UNICORN_DEPTH if _logo_plaque_mode() else rk_depth
        if _logo_plaque_mode():
            logo = _join_objects(parts, "RainbowKeys")
            logo.location.z = lid_top + _logo_glue_offset() + UNICORN_DEPTH / 2
            bpy.context.view_layer.objects.active = logo
            logo.select_set(True)
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            _assign_engrave_color(logo)
            print(f"RAINBOW KEYS: {width*10:.1f} x {height*10:.1f}mm plaque on lid, "
                  f"{n_islands} islands, {n_holes} holes, {n_pts} pts")
        else:
            zc = _z_top_cutter_center_z(lid_top, depth)
            for part in parts:
                part.location.z = zc
                bpy.context.view_layer.objects.active = part
                part.select_set(True)
                bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
                part.select_set(False)
            if _engrave_parts_into(lid, parts, "RainbowKeysEngrave", solver='EXACT'):
                print(f"RAINBOW KEYS: {width*10:.1f} x {height*10:.1f}mm engraved on lid, "
                      f"center ({dest_x*10:.1f}, {dest_y*10:.1f}) mm, "
                      f"{n_islands} islands, depth={depth*10:.2f}mm")
            else:
                print("RAINBOW KEYS: engrave failed")
    else:
        print("RAINBOW KEYS: logo build failed")

if OLED_ENABLED:
    lid_top = lid_z + LID_THICKNESS / 2
    pcb_left = (GRID_CENTER_X - BUTTON_OFFSET_X) - KEYPAD_LENGTH / 2
    oled_center_x = pcb_left - OLED_PAD_GAP - OLED_BOARD_WIDTH / 2
    oled_center_y = 0.0
    screen_x = oled_center_x
    bpy.ops.mesh.primitive_cube_add(size=2, location=(screen_x, oled_center_y, lid_z))
    oled_cut = bpy.context.object
    oled_cut.dimensions = (OLED_WINDOW_WIDTH, OLED_WINDOW_HEIGHT, 1.0)
    _apply_transform(oled_cut)
    _boolean_cut(lid, oled_cut, "OLEDWindow")
    _remove_mesh_object(oled_cut)
    if OLED_SCREW_HOLES:
        screw_x = OLED_BOARD_WIDTH / 2 - OLED_SCREW_INSET_X
        screw_y = OLED_BOARD_HEIGHT / 2 - OLED_SCREW_INSET_Y
        for i, (ox, oy) in enumerate((
                (oled_center_x - screw_x, oled_center_y + screw_y),
                (oled_center_x + screw_x, oled_center_y + screw_y),
                (oled_center_x - screw_x, oled_center_y - screw_y),
                (oled_center_x + screw_x, oled_center_y - screw_y),
        )):
            bpy.ops.mesh.primitive_cylinder_add(
                radius=OLED_SCREW_DIA / 2,
                depth=LID_THICKNESS + 0.2,
                vertices=12,
                location=(ox, oy, lid_z))
            hole = bpy.context.object
            _apply_transform(hole)
            _boolean_cut(lid, hole, f"OLEDMount{i}")
            _remove_mesh_object(hole)
    print(f"LID OLED: one window {OLED_WINDOW_WIDTH*10:.1f} x "
          f"{OLED_WINDOW_HEIGHT*10:.1f} mm at x={screen_x*10:.1f} mm")
    if OLED_BEZEL_ENABLED:
        _build_oled_bezel(oled_center_x, oled_center_y, lid_top)

# === FIT CHECK ===
# Assembled keypad should match the 60 x 101 x 16mm spec
assembly = [pcb] + ([pico] if PICO_ENABLED and pico is not None else [])
assembly_pts = [o.matrix_world @ v.co for o in assembly for v in o.data.vertices]
assembly_top = max(p.z for p in assembly_pts) - (BOX_FLOOR + KEYPAD_STANDOFF_HEIGHT)
assy_dx = (max(p.x for p in assembly_pts) - min(p.x for p in assembly_pts))
assy_dy = (max(p.y for p in assembly_pts) - min(p.y for p in assembly_pts))
print(f"FIT: keypad assembly is "
      f" {assy_dx*10:.1f} x {assy_dy*10:.1f} x {assembly_top*10:.1f}mm "
      f"(spec {KEYPAD_LENGTH*10:.0f} x {KEYPAD_WIDTH*10:.0f} "
      f"x {KEYPAD_HEIGHT*10:.0f}mm)")

header_top = KEYPAD_PCB_TOP_Z + HEADER_HEIGHT
if PICO_ENABLED:
    if header_top > lid_underside + 0.02 and not LID_BUMP_ENABLED:
        _warn("keypad headers may interfere with the lid")
    pico_lid_gap = None
    if pico is not None:
        pico_pts = [pico.matrix_world @ v.co for v in pico.data.vertices]
        pico_top = max(p.z for p in pico_pts)
        pico_lid_gap = lid_underside - pico_top
        if (not LID_BUMP_ENABLED) and pico_top > lid_underside:
            _warn(f"Pico top is {(pico_top - lid_underside)*10:.1f}mm above the lid underside")
        if LID_BUMP_ENABLED and cover_bounds is not None:
            cminx, cmaxx, cminy, cmaxy, ctop = cover_bounds
            px0, px1 = min(p.x for p in pico_pts), max(p.x for p in pico_pts)
            py0, py1 = min(p.y for p in pico_pts), max(p.y for p in pico_pts)
            if LID_BUMP_USB and PICO_USB_WIDTH > USB_WIDTH + USB_COVER_SLACK:
                _warn("Pico USB connector may interfere with cover")
            if pico_top + 0.05 > ctop:
                _warn("Pico may interfere with cover")
            cover_side = min(px0 - cminx, cmaxx - px1, py0 - cminy, cmaxy - py1)
            if cover_side < 0.15:
                _warn(f"Pico-cover clearance is only {cover_side*10:.1f}mm")
            if PICO_COVER_SNAP:
                if (SNAP_ALIGN_BOSS_DIA - SNAP_ALIGN_HOLE_DIA) / 2 < 0.10:
                    _warn("Pico alignment socket leaves a thin cover wall")
                if SNAP_ALIGN_HOLE_DIA / 2 > LID_BUMP_MARGIN:
                    _warn("Pico alignment posts may collide with the Pico")
            if PICO_COVER_SCREWS:
                oox0, oox1 = cminx - LID_BUMP_WALL, cmaxx + LID_BUMP_WALL
                ooy0, ooy1 = cminy - LID_BUMP_WALL, cmaxy + LID_BUMP_WALL
                span_x = oox1 - oox0
                span_y = ooy1 - ooy0
                if LID_BUMP_WALL < PICO_COVER_INSERT_DIA + 0.08:
                    _warn("Pico lid flange is thinner than insert bore — widen LID_BUMP_WALL")

if USB_ENABLED:
    if USB_WIDTH + 0.04 < PICO_USB_WIDTH:
        _warn("USB opening is narrower than the Pico USB-C housing")
    if USB_HEIGHT < 0.40:
        _warn("USB opening may be too short for a USB-C housing")
    if usb_z is not None and not (LID_BUMP_ENABLED and LID_BUMP_USB):
        if usb_z + USB_HEIGHT / 2 > BOX_HEIGHT:
            _warn(f"USB cutout reaches {(usb_z + USB_HEIGHT/2)*10:.1f}mm but the wall "
                  f"ends at {BOX_HEIGHT*10:.1f}mm")

FDM_SNAP_MIN = 0.030  # 0.30mm
for label, clr in (
        ("lid", LID_SNAP_CLEARANCE),
        ("Pico cover", PICO_SNAP_CLEARANCE),
        ("power-bank door", POWER_BANK_SNAP_CLEARANCE)):
    if label == "Pico cover" and not PICO_COVER_SNAP:
        continue
    if clr < FDM_SNAP_MIN:
        _warn(f"snap clearance below recommended FDM tolerance "
              f"({label} {clr*10:.2f}mm < {FDM_SNAP_MIN*10:.2f}mm)")

if SPEAKERS_ENABLED:
    screw_r = SPEAKER_SCREW_SPACING / 2
    body_r = SPEAKER_BODY_DIA / 2
    flange_r = SPEAKER_FLANGE / 2
    if screw_r + SPEAKER_SCREW_DIA / 2 < body_r:
        _warn("speaker screw holes sit inside the acoustic opening")
    rim = flange_r - (screw_r + SPEAKER_SCREW_DIA / 2)
    if rim < 0.12:
        _warn(f"speaker screw lands only {max(rim, 0)*10:.1f}mm inside the flange")
    edge_left = SPEAKER_EDGE_INSET - body_r
    if edge_left < 0.40:
        _warn(f"speaker opening leaves only {edge_left*10:.1f}mm to the box end")
    floor_clear = SPEAKER_Z_OFFSET - body_r
    if floor_clear < 0.40:
        _warn(f"speaker opening leaves only {floor_clear*10:.1f}mm to the floor")

if POWER_BANK_ENABLED:
    if POWER_BANK_LID_THICKNESS < 0.20:
        _warn("power-bank door is thinner than 2mm and may flex")
    if POWER_BANK_LID_SNAP and POWER_BANK_SNAP_CLEARANCE > 0.060:
        _warn("power-bank door clearance is loose; snaps may not hold")
    if POWER_BANK_MOUNT_ENABLED:
        span_x = POWER_BANK_WIDTH - 2 * POWER_BANK_MOUNT_INSET_X
        span_z = POWER_BANK_HEIGHT - 2 * POWER_BANK_MOUNT_INSET_Z
        if span_x < 4.0 or span_z < 3.0:
            _warn("power-bank mount spacing is tight")
        if INSERT_HARDWARE_M3_BORE_DIA_MM >= INSERT_HARDWARE_M3_INSERT_OD_MM:
            _warn("M3 insert bore is not undersized — heat-set grip may be weak")
        if INSERT_HARDWARE_M3_BORE_DIA_MM < 3.5:
            _warn("M3 insert bore may be too tight to install")
    if POWER_BANK_CABLE_W < 0.70 or POWER_BANK_CABLE_H < 0.40:
        _warn("power-bank cable opening may pinch a USB lead")
    door_span = max(POWER_BANK_WIDTH, POWER_BANK_HEIGHT)
    if POWER_BANK_LID_THICKNESS < 0.30 and door_span > 7.0 and POWER_BANK_DOOR_RIB <= 0:
        _warn("power-bank door has no perimeter rib and may flex")

if BOX_WALL < 0.15:
    _warn(f"enclosure wall {BOX_WALL*10:.1f}mm is below typical FDM strength")
if LID_THICKNESS < 0.12:
    _warn(f"lid {LID_THICKNESS*10:.1f}mm is thin for a 185x135mm part with openings")
if SNAP_TAB_THICKNESS < 0.08:
    _warn("snap tabs are thinner than 0.8mm and may snap off")
if LID_WALL_SNAP and LID_SNAP_CATCH_INTO - (SNAP_HOOK_DEPTH + LID_SNAP_CLEARANCE + 0.10) < 0.12:
    _warn("lid snap catch wall is suspiciously thin")
if LID_MOUNT_ENABLED:
    if INSERT_HARDWARE_M3_BORE_DIA_MM >= INSERT_HARDWARE_M3_INSERT_OD_MM:
        _warn("corner-post insert bore is not undersized — heat-set grip may be weak")
    if LID_INSERT_POLE_DIA < LID_INSERT_HOLE_DIA + 0.25:
        _warn("lid insert corner pole is narrow for heat-set inserts")

if KEYPAD_HEADERS_ENABLED and KEYPAD_BASE_ENABLED:
    header_y = HEADER_PIN_COUNT * HEADER_PIN_PITCH / 2
    header_xy = (
        PICO_CENTER_X - (BREAKOUT_ROW_SPACING if BREAKOUT_HEADERS_ENABLED
                         else HEADER_ROW_SPACING) / 2 - HEADER_BODY_WIDTH / 2,
        PICO_CENTER_X + (BREAKOUT_ROW_SPACING if BREAKOUT_HEADERS_ENABLED
                         else HEADER_ROW_SPACING) / 2 + HEADER_BODY_WIDTH / 2,
        PICO_CENTER_Y - header_y, PICO_CENTER_Y + header_y)
    for rail in keypad_rail_boxes:
        if _xy_overlap(rail, header_xy):
            _warn("keypad support rails may interfere with headers")
            break

# --- geometry collision checks ---
pcb_cx = GRID_CENTER_X - BUTTON_OFFSET_X
keypad_xy = (
    pcb_cx - KEYPAD_LENGTH / 2, pcb_cx + KEYPAD_LENGTH / 2,
    GRID_CENTER_Y - KEYPAD_WIDTH / 2, GRID_CENTER_Y + KEYPAD_WIDTH / 2)
oled_xy = None
if OLED_ENABLED:
    pcb_left = pcb_cx - KEYPAD_LENGTH / 2
    oled_cx = pcb_left - OLED_PAD_GAP - OLED_BOARD_WIDTH / 2
    oled_xy = (
        oled_cx - OLED_BOARD_WIDTH / 2, oled_cx + OLED_BOARD_WIDTH / 2,
        -OLED_BOARD_HEIGHT / 2, OLED_BOARD_HEIGHT / 2)
    shelf_right = pcb_cx + TOP_ELEC_SHELF_WIDTH / 2
    inner_right = BOX_LENGTH / 2 - BOX_WALL
    if shelf_right > inner_right - 0.20:
        _warn("electronics shelf is closer than 2 mm to the right wall")
    keypad_left = GRID_CENTER_X - grid_total_width / 2
    oled_right = oled_cx + OLED_BOARD_WIDTH / 2
    if keypad_left < oled_right + 0.20:
        _warn("keypad grid is closer than 2 mm to the OLED board")

pcb_rib_air = lid_underside - KEYPAD_PCB_TOP_Z - LID_RIB_HEIGHT
if LID_RIB_ENABLED and pcb_rib_air < 0.10:
    _warn("lid ribs may collide with keypad PCB/components")

snap_keep = SNAP_TAB_WIDTH / 2 + 0.15
for rib in lid_rib_boxes:
    if _xy_overlap(rib, keypad_xy):
        _warn("lid ribs vs keypad")
    if oled_xy and _xy_overlap(rib, oled_xy):
        _warn("lid ribs vs OLED")
    if cover_bounds is not None:
        cminx, cmaxx, cminy, cmaxy, _ctop = cover_bounds
        if _xy_overlap(rib, (cminx, cmaxx, cminy, cmaxy)):
            _warn("lid ribs vs Pico cover")
    for sx, sy in lid_snap_sites:
        snap_xy = (sx - snap_keep, sx + snap_keep, sy - snap_keep, sy + snap_keep)
        if _xy_overlap(rib, snap_xy):
            _warn("lid ribs vs snap locations")
            break

if PICO_ENABLED and pico is not None and cover_bounds is not None:
    pico_pts = [pico.matrix_world @ v.co for v in pico.data.vertices]
    px0, px1 = min(p.x for p in pico_pts), max(p.x for p in pico_pts)
    py0, py1 = min(p.y for p in pico_pts), max(p.y for p in pico_pts)
    pz1 = max(p.z for p in pico_pts)
    cminx, cmaxx, cminy, cmaxy, ctop = cover_bounds
    if px0 < cminx or px1 > cmaxx or py0 < cminy or py1 > cmaxy or pz1 > ctop:
        _warn("Pico vs Pico cover")
    for rib in lid_rib_boxes:
        if _xy_overlap(rib, (px0, px1, py0, py1)):
            _warn("lid ribs vs Pico")
            break
    if cover_usb_box is not None:
        slot_w = cover_usb_box[1] - cover_usb_box[0]
        slot_h = cover_usb_box[5] - cover_usb_box[4]
        if PICO_USB_WIDTH > slot_w + 0.01:
            _warn("Pico USB vs cover opening")
        if (PICO_THICKNESS - PICO_PCB_THICKNESS) > slot_h + 0.01:
            _warn("Pico USB vs cover opening")

if POWER_BANK_ENABLED:
    if pb_opening_y is not None:
        for gbox in pb_gusset_boxes:
            if gbox[2] < pb_opening_y + 0.30:
                _warn("power-bank gussets vs door")
                break
    if pb_cable_box is not None:
        cable_xy = pb_cable_box[:4]
        for gbox in pb_gusset_boxes:
            if _xy_overlap(gbox[:4], cable_xy):
                _warn("power-bank gussets vs cable opening")
                break

if SPEAKERS_ENABLED:
    flange_r = SPEAKER_FLANGE / 2
    if SPEAKER_EDGE_INSET - flange_r < 0.15:
        _warn("speaker mounting area vs enclosure edges")
    if SPEAKER_Z_OFFSET - flange_r < 0.10:
        _warn("speaker mounting area vs enclosure edges")

# === PROTOTYPE COUPONS (same parameters as the enclosure) ===
def _build_prototype_coupons():
    ox = BOX_LENGTH / 2 + 4.0
    spacing_y = 3.6
    z0 = 0.5

    def _plate(name, loc, dims):
        bpy.ops.mesh.primitive_cube_add(size=2, location=loc)
        obj = bpy.context.object
        obj.dimensions = dims
        _apply_transform(obj)
        obj.name = name
        return obj

    # 1. Main lid snap: lid strip + tab + catch wall with pocket
    y = 2.5 * spacing_y
    plate = _plate("Test_LidSnap", (ox, y, z0), (2.2, 1.4, LID_THICKNESS))
    tab = _make_snap_tab(
        "Test_LidSnapTab",
        thickness=LID_SNAP_TAB_THICKNESS,
        length=LID_SNAP_TAB_LENGTH)
    tab.location = (ox, y + 0.70, z0 - LID_THICKNESS / 2 - LID_SNAP_TAB_LENGTH)
    tab.rotation_euler = (0.0, 0.0, math.pi / 2)
    _apply_transform(tab)
    _boolean_union(plate, tab, "TestLidTab")
    bpy.data.objects.remove(tab)
    wall = _plate("Test_LidSnapWall", (ox, y + 1.55, z0 - 0.55), (2.2, BOX_WALL + 0.22, 1.4))
    wall_y = y + 1.55 - (BOX_WALL + 0.22) / 2
    clr = LID_SNAP_CLEARANCE
    pocket_d = SNAP_HOOK_DEPTH + clr + 0.10
    bpy.ops.mesh.primitive_cube_add(size=2, location=(
        ox, wall_y + pocket_d / 2,
        z0 - LID_THICKNESS / 2 - LID_SNAP_TAB_LENGTH + SNAP_LEAD_IN
        + (SNAP_ENGAGE_DEPTH + clr) / 2))
    pocket = bpy.context.object
    pocket.dimensions = (
        SNAP_TAB_WIDTH + 2 * clr, pocket_d,
        SNAP_ENGAGE_DEPTH + clr + SNAP_LEAD_IN + 0.08)
    _apply_transform(pocket)
    _boolean_cut(wall, pocket, "TestLidPocket")
    bpy.data.objects.remove(pocket)
    _parent_keep(wall, plate)

    # 2. Pico cover snap: separate tab plate and receiver plate (printable pair)
    y = 1.5 * spacing_y
    base = _plate("Test_PicoSnap", (ox - 0.9, y, z0), (1.6, 1.4, LID_THICKNESS))
    tab = _make_snap_tab("Test_PicoSnapTab")
    tab.location = (ox - 0.9 + 0.80, y, z0 - SNAP_TAB_LENGTH)
    _apply_transform(tab)
    _boolean_union(base, tab, "TestPicoTab")
    bpy.data.objects.remove(tab)
    recv_plate = _plate("Test_PicoSnapRecv", (ox + 0.9, y, z0), (1.6, 1.4, LID_THICKNESS))
    recv = _make_snap_receiver("Test_PicoSnapHook", PICO_SNAP_CLEARANCE)
    recv.location = (ox + 0.9 - 0.80, y, z0 - LID_THICKNESS / 2)
    _apply_transform(recv)
    _boolean_union(recv_plate, recv, "TestPicoRecv")
    bpy.data.objects.remove(recv)
    _parent_keep(recv_plate, base)

    # 3. Power-bank snap: printable pair
    y = 0.5 * spacing_y
    base = _plate("Test_PowerBankSnap", (ox - 0.9, y, z0), (1.6, 1.4, POWER_BANK_LID_THICKNESS))
    tab = _make_snap_tab("Test_PBSnapTab")
    tab.location = (ox - 0.9 + 0.80, y, z0 - SNAP_TAB_LENGTH)
    _apply_transform(tab)
    _boolean_union(base, tab, "TestPBTab")
    bpy.data.objects.remove(tab)
    recv_plate = _plate("Test_PBSnapRecv", (ox + 0.9, y, z0), (1.6, 1.4, POWER_BANK_WALL + 0.15))
    recv = _make_snap_receiver("Test_PBSnapHook", POWER_BANK_SNAP_CLEARANCE)
    recv.location = (ox + 0.9 - 0.80, y, z0 - (POWER_BANK_WALL + 0.15) / 2)
    _apply_transform(recv)
    _boolean_union(recv_plate, recv, "TestPBRecv")
    bpy.data.objects.remove(recv)
    _parent_keep(recv_plate, base)

    # 4. Alignment post + socket
    y = -0.5 * spacing_y
    post_h = LID_THICKNESS + SNAP_ALIGN_HEIGHT
    bpy.ops.mesh.primitive_cylinder_add(
        radius=SNAP_ALIGN_DIA / 2, depth=post_h, vertices=16,
        location=(ox - 0.55, y, z0 + post_h / 2 - LID_THICKNESS / 2))
    post = bpy.context.object
    post.name = "Test_AlignPost"
    _apply_transform(post)
    block = _plate("Test_AlignSocket", (ox + 0.55, y, z0 + SNAP_ALIGN_HEIGHT / 2),
                   (SNAP_ALIGN_BOSS_DIA + 0.20, SNAP_ALIGN_BOSS_DIA + 0.20,
                    SNAP_ALIGN_HEIGHT + 0.20))
    bpy.ops.mesh.primitive_cylinder_add(
        radius=SNAP_ALIGN_HOLE_DIA / 2,
        depth=SNAP_ALIGN_HEIGHT + 0.30, vertices=16,
        location=(ox + 0.55, y, z0 + SNAP_ALIGN_HEIGHT / 2))
    hole = bpy.context.object
    _apply_transform(hole)
    _boolean_cut(block, hole, "TestAlignHole")
    bpy.data.objects.remove(hole)
    _parent_keep(block, post)

    # 5. USB opening in a wall coupon (cover-sized slot + lead-in)
    y = -1.5 * spacing_y
    usb_w = USB_WIDTH + USB_COVER_SLACK
    usb_h = USB_HEIGHT + USB_COVER_SLACK
    wall = _plate("Test_USB", (ox, y, z0), (usb_w + 1.2, BOX_WALL, usb_h + 1.2))
    bpy.ops.mesh.primitive_cube_add(size=2, location=(ox, y, z0))
    cut = bpy.context.object
    cut.dimensions = (usb_w, BOX_WALL * 3, usb_h)
    _apply_transform(cut)
    _boolean_cut(wall, cut, "TestUSBCut")
    bpy.data.objects.remove(cut)
    if USB_COVER_CHAMFER > 0:
        ch = USB_COVER_CHAMFER
        bpy.ops.mesh.primitive_cube_add(size=2, location=(ox, y - BOX_WALL / 2, z0))
        chamfer = bpy.context.object
        chamfer.dimensions = (usb_w + 0.04, ch * 1.6, usb_h + ch)
        chamfer.rotation_euler = (math.radians(45.0), 0.0, 0.0)
        _apply_transform(chamfer)
        _boolean_cut(wall, chamfer, "TestUSBChamfer")
        bpy.data.objects.remove(chamfer)

    # 6. OLED screw hole
    y = -2.5 * spacing_y
    pad = _plate("Test_OLEDScrew", (ox, y, z0), (1.6, 1.6, LID_THICKNESS))
    bpy.ops.mesh.primitive_cylinder_add(
        radius=OLED_SCREW_DIA / 2, depth=LID_THICKNESS + 0.20, vertices=16,
        location=(ox, y, z0))
    hole = bpy.context.object
    _apply_transform(hole)
    _boolean_cut(pad, hole, "TestOLEDHole")
    bpy.data.objects.remove(hole)

    print("PROTOTYPE: Test_LidSnap, Test_PicoSnap, Test_PowerBankSnap, "
          "Test_AlignPost, Test_USB, Test_OLEDScrew")


if PROTOTYPE_MODE:
    _build_prototype_coupons()

# === MECHANICAL REPORT ===
decor_min = min(DECOR_FEATURE_SPANS) if DECOR_FEATURE_SPANS else None
pico_cover_clr_mm = None
if cover_bounds is not None and PICO_ENABLED and pico is not None:
    pico_pts = [pico.matrix_world @ v.co for v in pico.data.vertices]
    cminx, cmaxx, cminy, cmaxy, _ctop = cover_bounds
    pico_cover_clr_mm = min(
        min(p.x for p in pico_pts) - cminx,
        cmaxx - max(p.x for p in pico_pts),
        min(p.y for p in pico_pts) - cminy,
        cmaxy - max(p.y for p in pico_pts)) * 10

print("======== MECHANICAL REPORT ========")
print(f"  enclosure: {BOX_LENGTH*10:.0f} x {BOX_WIDTH*10:.0f} x {BOX_HEIGHT*10:.0f} mm")
print(f"  wall: {BOX_WALL*10:.1f} mm   lid: {LID_THICKNESS*10:.1f} mm")
if LID_MOUNT_ENABLED:
    lid_hole_note = (
        f"{LID_SCREW_CLEAR_DIA*10:.1f} mm lid clearance holes"
        if LID_CORNER_SCREW_HOLES else "solid lid (no corner holes)")
    print(f"  lid mount: 4x M3 inserts in b PCB)")
if PICO_ENABLED:
    gap_txt = "n/a (cover opening)" if LID_BUMP_ENABLED else (
        f"{(lid_underside - (PICO_PCB_TOP_Z + PICO_THICKNESS - PICO_PCB_THICKNESS))*10:.1f} mm"
        if pico is None else f"{(lid_underside - max((pico.matrix_world @ v.co).z for v in pico.data.vertices))*10:.1f} mm")
    print(f"  Pico-to-lid: {gap_txt}")
    if pico_cover_clr_mm is not None:
        print(f"  Pico-cover clearance: {pico_cover_clr_mm:.1f} mm")
    if LID_BUMP_ENABLED and PICO_COVER_FUSE_TO_LID:
        print("  Pico bump: integrated in BoxBaseLid (no separate cover or mount holes)")
    elif LID_BUMP_ENABLED and PICO_COVER_SCREWS:
        print(f"  Pico cover mount: 4 M3 holes in PicoCover, inserts in BoxBaseLid "
              f"({PICO_COVER_INSERT_DIA*10:.1f} x {PICO_COVER_INSERT_DEPTH*10:.1f} mm bore)")
    elif LID_BUMP_ENABLED and PICO_COVER_SNAP:
        print(f"  Pico cover mount: snap-fit ({PICO_SNAP_CLEARANCE*10:.2f} mm clearance)")
print(f"  USB opening: {USB_WIDTH*10:.1f} x {USB_HEIGHT*10:.1f} mm "
      f"(cover {(USB_WIDTH+USB_COVER_SLACK)*10:.1f} x {(USB_HEIGHT+USB_COVER_SLACK)*10:.1f} mm)")
if POWER_BANK_ENABLED:
    print(f"  power-bank bay: {POWER_BANK_WIDTH*10:.0f} x {POWER_BANK_HEIGHT*10:.0f} x "
          f"{POWER_BANK_DEPTH*10:.0f} mm")
    print(f"  power-bank gussets: "
          + ("on" if POWER_BANK_GUSSET_ENABLED else "off")
          + (f", {POWER_BANK_GUSSET_THICKNESS*10:.0f} mm reach, "
             f"{POWER_BANK_GUSSET_HEIGHT*10:.0f} mm tall" if POWER_BANK_GUSSET_ENABLED else ""))
    pb_door_note = (
        f"{POWER_BANK_SNAP_CLEARANCE*10:.2f} mm snap clearance"
        if POWER_BANK_LID_SNAP else "flat plate, no snaps")
    print(f"  power-bank door: {POWER_BANK_LID_THICKNESS*10:.1f} mm thick, {pb_door_note}")
    print(f"  power-bank cable: {POWER_BANK_CABLE_W*10:.0f} x {POWER_BANK_CABLE_H*10:.0f} mm")
    if POWER_BANK_MOUNT_ENABLED:
        print(f"  power-bank mount: 4x M3 heat-set inserts in bay bosses "
              f"({POWER_BANK_INSERT_HOLE_DIA*10:.1f} x {POWER_BANK_INSERT_DEPTH*10:.1f} mm), "
              f"{POWER_BANK_SCREW_CLEAR_DIA*10:.1f} mm screw clearance in box back")
if SPEAKERS_ENABLED:
    print(f"  speaker opening: {SPEAKER_BODY_DIA*10:.1f} mm body, "
          f"{SPEAKER_FLANGE*10:.0f} mm flange, "
          f"{SPEAKER_SCREW_DIA*10:.1f} mm screws @ {SPEAKER_SCREW_SPACING*10:.0f} mm")
if decor_min is not None:
    print(f"  min decorative feature: {decor_min*10:.2f} mm "
          f"(skipped {DECOR_SKIPPED_ISLANDS} islands, {DECOR_SKIPPED_HOLES} holes)")
else:
    print("  min decorative feature: n/a")
if FIT_WARNINGS:
    print("  warnings:")
    for w in FIT_WARNINGS:
        print(f"    WARNING: {w}")
else:
    print("  warnings: none")
print("===================================")

for obj_name, aabb in engrave_paints:
    obj = bpy.data.objects.get(obj_name)
    if obj is None:
        continue
    mat_idx = _add_engrave_materials(obj)
    n = _paint_aabb(obj, mat_idx, *aabb)
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.shade_flat()
    print(f"{obj_name} engraved faces painted: {n}")

_set_solid_material_shading()

if PRINT_MODE:
    dropped = []
    for obj_name in PRINT_DROP_OBJECTS:
        obj = bpy.data.objects.get(obj_name)
        if obj is None:
            continue
        mesh = obj.data if obj.type == 'MESH' else None
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        dropped.append(obj_name)
    if dropped:
        print(f"PRINT: removed reference objects: {', '.join(dropped)}")

_purge_legacy_support_pole_objects()

if ASSEMBLY_PARENT_TO_BOX:
    box_root = bpy.data.objects.get("BoxBase")
    if box_root:
        parented = []
        for name in ASSEMBLY_PARENT_NAMES:
            child = bpy.data.objects.get(name)
            if child is None or child == box_root:
                continue
            mw = child.matrix_world.copy()
            child.parent = box_root
            child.matrix_world = mw
            parented.append(name)
        if parented:
            print(f"ASSEMBLY: parented {len(parented)} part(s) under BoxBase — "
                  f"{', '.join(parented)}")

bpy.ops.object.select_all(action='DESELECT')
box_sel = bpy.data.objects.get("BoxBase")
if box_sel:
    box_sel.select_set(True)
    bpy.context.view_layer.objects.active = box_sel
current = bpy.data.filepath
if current and current.lower().endswith(".blend") and os.path.isfile(current):
    bpy.ops.wm.save_mainfile()
    print(f"SAVED: {current}")
else:
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_SAVE_PATH)
    print(f"SAVED: {BLEND_SAVE_PATH}")

if BEZEL_EXPORT_STL and OLED_BEZEL_ENABLED and bpy.data.objects.get("OLED_Bezel"):
    import sys
    if os.path.join(PROJECT_DIR, "enclosure") not in sys.path:
        sys.path.insert(0, os.path.join(PROJECT_DIR, "enclosure"))
    import export_print
    export_print.EXPORT_ONLY = ("OLED_Bezel",)
    export_print.LAYOUT_PARTS_ON_BED = False
    export_print.OPEN_BLEND_IF_NEEDED = False
    exports = export_print.run_export()
    if exports:
        print(f"BEZEL STL (slicer, mm): {exports[0][1]}")
        print("BEZEL STL (Blender fit-check, cm): 10_oled_bezel_scene.stl")
