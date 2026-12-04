"""
export_print.py — Join print assemblies and export STLs for the RGB MIDI enclosure.

Run after encloser.py has saved the .blend file.

Headless:
  blender --background "old/model/rgb_enclouser.blend" --python enclosure/export_print.py

Inside Blender (Text Editor → Run Script) with the enclosure blend open:
  import export_print   # or paste/run this file
"""

import bpy
import math
import os
import struct
from datetime import datetime
from mathutils import Matrix, Vector


def _project_dir():
    """Folder that contains encloser.py."""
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
import sys
if os.path.join(PROJECT_DIR, "enclosure") not in sys.path:
    sys.path.insert(0, os.path.join(PROJECT_DIR, "enclosure"))
import m3_hardware

BLEND_SOURCE = os.path.join(PROJECT_DIR, "old", "model", "rgb_enclouser.blend")
BLEND_PRINT_READY = os.path.join(PROJECT_DIR, "old", "model", "rgb_enclouser_print_ready.blend")
STL_DIR = os.path.join(PROJECT_DIR, "old", "model", "stl")
MANIFEST_PATH = os.path.join(STL_DIR, "PRINT_NOTES.txt")

# From m3_hardware.py (same constants as encloser.py). See enclosure/README.md.
INSERT_HARDWARE_NOTES = m3_hardware.insert_hardware_print_notes() + """

  Logos (encloser.py LOGO_MODE):
    - "engrave" (default): recessed ~0.45 mm in BoxBase, BoxBaseLid, PowerBankLid.
    - "plaque": separate Unicorn / RainbowKeys STLs with thin backing sheet.

  Pico bump: printed as part of BoxBaseLid when PICO_COVER_FUSE_TO_LID (default).
"""

# encloser.py builds in cm; slicers expect mm.
CM_TO_MM = 10.0
# Also write a *_scene.stl at 1.0 so imports match the cm scene (encloser.py / .blend).
EXPORT_SCENE_CM_SUFFIX = "_scene"
EXPORT_SCENE_CM_PARTS = ("OLED_Bezel",)

# Open rgb_enclouser.blend when the scene has no valid print mesh (avoids exporting the default cube).
OPEN_BLEND_IF_NEEDED = True

# Reject exports smaller than this (BoxBaseLid is ~4k+ faces).
MIN_EXPORT_VERTS = {
    "BoxBaseLid": 500,
    "BoxBase": 500,
    "OLED_Bezel": 40,
}
MIN_EXPORT_STL_TRIANGLES = 500
MIN_EXPORT_STL_TRIANGLES_BY_PART = {
    "OLED_Bezel": 80,
}

# Save a joined copy of the scene after preparation.
SAVE_PRINT_READY_BLEND = False

# Spread oriented parts side-by-side in the saved print-ready blend (cm gap).
LAYOUT_PARTS_ON_BED = True
LAYOUT_GAP = 2.0

# Extra rotation applied in world space before export (radians, XYZ).
# Coordinates match encloser.py: Z up, front +Y, back -Y, floor Z=0.
PRINT_ORIENTATIONS = {
    # Upright — floor already on Z=0 (no power-bank bay attached).
    "BoxBase": (0.0, 0.0, 0.0),
    # Bay shell + gussets; upright, door opening toward the back (-Y).
    "PowerBankBay": (0.0, 0.0, 0.0),
    # Exterior up — Pico bump, keypad openings, and engrave print without burying the bump in the bed.
    "BoxBaseLid": (0.0, 0.0, 0.0),
    # Flip — keypad rails and standoffs point up without supports.
    "TopElecShelf": (math.pi, 0.0, 0.0),
    "BottomElecShelf": (math.pi, 0.0, 0.0),
    "WallLedges": (math.pi, 0.0, 0.0),
    # Opening already faces -Z; logo/exterior already faces +Z.
    "PicoCover": (0.0, 0.0, 0.0),
    # Lay the back door flat; outer logo face ends up pointing +Z.
    "PowerBankLid": (math.pi / 2, 0.0, 0.0),
    # Front plaque is vertical on +Y; rotate to flat with engrave up.
    "Unicorn": (math.pi / 2, 0.0, 0.0),
    # Already flat on the lid with engrave facing +Z.
    "RainbowKeys": (0.0, 0.0, 0.0),
    # Built flat in encloser.py (back on Z=0, thickness +Z).
    "OLED_Bezel": (0.0, 0.0, 0.0),
}

# Remove reference / test geometry before export.
DROP_OBJECTS = (
    "PicoRGBKeypad",
    "Pico",
)
DROP_NAME_PREFIXES = ("Test_", "Button_", "Socket", "Breakout", "Pico_")

# Parented children merged into each root part before export.
ASSEMBLY_JOINS = {
    "BoxBase": {
        "prefixes": (),
        "exact": (),
    },
    "PowerBankBay": {
        "prefixes": (),
        "exact": (),
    },
    "BoxBaseLid": {
        "prefixes": ("SnapReceiver_", "AlignmentPost_"),
        "exact": (),
    },
    "PicoCover": {
        "prefixes": ("SnapTab_",),
        "exact": (),
    },
    "PowerBankLid": {
        "prefixes": (),
        "exact": ("PowerBankLogo",),
    },
}

# Join child meshes into parent before export (if still separate in the blend).
# Pico cover logo is boolean-unioned into the bump shell before lid fuse (encloser.py).
EXTRA_JOINS = ()

# None exports every part below. A tuple limits the run to those object names.
EXPORT_ONLY = None

# (object name, stl filename, print-orientation note for manifest)
EXPORT_PARTS = (
    ("BoxBase", "01_box_base.stl",
     "Upright on bed. Glue-guide pockets for 8 wall ledges; lid corner inserts + "
     "power-bank screw holes."),
    ("BoxBaseLid", "02_boxbase_lid.stl",
     "Flat on bed — exterior up (Pico bump, keys, OLED openings up). Underside ribs "
     "on the plate; light brim if needed. M3 screws into corner inserts in BoxBase posts."),
    ("WallLedges", "05_wall_ledges.stl",
     "Flat on bed — bores up. Eight brackets (keypad + elec heights); "
     "glue to BoxBase pockets, heat-set M3 inserts from top."),
    ("TopElecShelf", "03_top_elec_shelf.stl", "Flat on bed — rails and standoffs up."),
    ("BottomElecShelf", "04_bottom_elec_shelf.stl", "Flat on bed — amp glue pocket up."),
    ("PowerBankLid", "06_power_bank_door.stl", "Flat plate on bed — plain inside down, logo outside up."),
    ("Unicorn", "07_unicorn_plaque.stl",
     "Flat on bed — backing sheet down, art up. One piece; glue to front panel."),
    ("RainbowKeys", "08_rainbow_keys_plaque.stl",  # gitleaks:allow -- object/STL names, not a credential
     "Flat on bed — backing sheet down, art up. One piece; glue to lid."),
    ("PowerBankBay", "09_power_bank_bay.stl",
     "Upright on bed. Press 4x M3 heat-set inserts into rear-wall bores; "
     "screw bay to BoxBase through back-wall clearance holes."),
    ("OLED_Bezel", "10_oled_bezel.stl",
     "Flat on bed — flat back down, cosmetic face up. File is millimeters (for the slicer). "
     "For Blender fit-check, import 10_oled_bezel_scene.stl instead (cm, matches encloser.py)."),
)

# Parts listed here are exported only when the object exists in the blend.
OPTIONAL_PARTS = (
    "Unicorn", "RainbowKeys", "PowerBankLid",
    "PowerBankBay", "TopElecShelf", "BottomElecShelf", "WallLedges",
    "OLED_Bezel",
)


def _mesh_descendants(obj):
    out = []
    for child in obj.children:
        if child.type == "MESH":
            out.append(child)
        out.extend(_mesh_descendants(child))
    return out


def _part_mesh_ready(name):
    obj = bpy.data.objects.get(name)
    if obj is None or obj.type != "MESH":
        return False
    need = MIN_EXPORT_VERTS.get(name, 1)
    return len(obj.data.vertices) >= need


def _scene_ready_for_export(part_names):
    return all(_part_mesh_ready(n) for n in part_names)


def _missing_required_parts(part_names):
    """Required parts for this export batch (optional names may be absent)."""
    names = tuple(part_names)
    return [n for n in names if n not in OPTIONAL_PARTS and not _part_mesh_ready(n)]


def _ensure_blend_loaded(part_names=()):
    names = tuple(part_names) or tuple(p[0] for p in EXPORT_PARTS)
    if bpy.data.objects and not _missing_required_parts(names):
        current = bpy.data.filepath or "(unsaved)"
        print(f"Using open blend: {current}")
        return
    if not OPEN_BLEND_IF_NEEDED:
        return
    if not os.path.isfile(BLEND_SOURCE):
        raise FileNotFoundError(
            f"Blend not found: {BLEND_SOURCE}\n"
            "Run encloser.py first, or open the blend manually.")
    print(
        "Opening enclosure blend (current scene missing valid mesh or wrong file): "
        f"{BLEND_SOURCE}")
    bpy.ops.wm.open_mainfile(filepath=BLEND_SOURCE)
    missing = _missing_required_parts(names)
    if missing:
        raise RuntimeError(
            f"After loading blend, still missing valid mesh for: {', '.join(missing)}. "
            "Run encloser.py to rebuild.")
    print(f"Opened: {BLEND_SOURCE}")


def _should_drop(name):
    if name in DROP_OBJECTS:
        return True
    return any(name.startswith(p) for p in DROP_NAME_PREFIXES)


def _drop_non_print_objects():
    removed = []
    for obj in list(bpy.data.objects):
        if not _should_drop(obj.name):
            continue
        mesh = obj.data if obj.type == "MESH" else None
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        removed.append(obj.name)
    if removed:
        print(f"Dropped reference objects: {', '.join(sorted(removed))}")
    return removed


def _join_meshes_into(root, parts, label):
    parts = [p for p in parts if p is not None and p != root]
    if not parts:
        return 0
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    for part in parts:
        part.select_set(True)
    bpy.context.view_layer.objects.active = root
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.join()
    root.name = label
    return len(parts)


def _join_children_of(root_name, prefixes=(), exact=()):
    root = bpy.data.objects.get(root_name)
    if root is None:
        print(f"JOIN skip: {root_name} not in scene")
        return 0
    if root.type != "MESH":
        print(f"JOIN skip: {root_name} is not a mesh")
        return 0

    exact_set = set(exact)
    to_join = []
    for child in _mesh_descendants(root):
        if child.name in exact_set or any(child.name.startswith(p) for p in prefixes):
            to_join.append(child)

    n = _join_meshes_into(root, to_join, root_name)
    if n:
        print(f"JOIN {root_name}: merged {n} child mesh(es)")
    return n


def _join_named_into(root_name, names):
    root = bpy.data.objects.get(root_name)
    if root is None:
        print(f"JOIN skip: {root_name} not in scene")
        return 0
    parts = [bpy.data.objects.get(n) for n in names]
    parts = [p for p in parts if p is not None]
    n = _join_meshes_into(root, parts, root_name)
    if n:
        print(f"JOIN {root_name}: merged {n} extra mesh(es): {', '.join(names)}")
    return n


def _prepare_assemblies():
    total = 0
    for root_name, spec in ASSEMBLY_JOINS.items():
        total += _join_children_of(
            root_name,
            prefixes=spec.get("prefixes", ()),
            exact=spec.get("exact", ()),
        )
    for root_name, names in EXTRA_JOINS:
        total += _join_named_into(root_name, names)
    return total


def _mesh_stats(obj):
    mesh = obj.data
    return len(mesh.vertices), len(mesh.polygons)


def _world_bbox(obj):
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    zs = [c.z for c in corners]
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def _rotation_matrix(rx, ry, rz):
    return (
        Matrix.Rotation(rx, 4, "X")
        @ Matrix.Rotation(ry, 4, "Y")
        @ Matrix.Rotation(rz, 4, "Z")
    )


def _apply_transform(obj):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    obj.select_set(False)


def _detach_for_export(obj):
    """World-space bake: parented lids must not use local location during orient."""
    if obj.parent is None:
        return
    mw = obj.matrix_world.copy()
    obj.parent = None
    obj.matrix_world = mw
    bpy.context.view_layer.update()


def _stl_triangle_count(filepath):
    with open(filepath, "rb") as f:
        if f.read(5) == b"solid":
            f.seek(0)
            text = f.read().decode("utf-8", errors="ignore")
            return text.lower().count("facet normal")
        f.seek(80)
        return struct.unpack("<I", f.read(4))[0]


def _verify_stl(filepath, min_triangles=MIN_EXPORT_STL_TRIANGLES):
    if not os.path.isfile(filepath):
        raise RuntimeError(f"STL not written: {filepath}")
    size = os.path.getsize(filepath)
    tris = _stl_triangle_count(filepath)
    if tris < min_triangles or size < 5000:
        raise RuntimeError(
            f"Bad STL {filepath}: {tris} triangles, {size} bytes "
            f"(expected >={min_triangles} tris). "
            "Open old/model/rgb_enclouser.blend and re-run export, or run encloser.py first.")


def _orient_for_print(obj, rotation=(0.0, 0.0, 0.0), rest_on_bed=True, center_xy=True):
    """Rotate into slicer orientation, then move bottom-center to the origin."""
    _detach_for_export(obj)
    rx, ry, rz = rotation
    if rx or ry or rz:
        obj.matrix_world = _rotation_matrix(rx, ry, rz) @ obj.matrix_world
        bpy.context.view_layer.update()

    if rest_on_bed or center_xy:
        mn = _world_bbox(obj)
        if center_xy:
            obj.location.x -= (mn[0] + mn[1]) / 2
            obj.location.y -= (mn[2] + mn[3]) / 2
        if rest_on_bed:
            obj.location.z -= mn[4]
        bpy.context.view_layer.update()

    _apply_transform(obj)
    rot_note = f"rotate({math.degrees(rx):.0f}, {math.degrees(ry):.0f}, {math.degrees(rz):.0f}) deg"
    print(f"ORIENT {obj.name}: {rot_note}, rest_on_bed={rest_on_bed}, center_xy={center_xy}")


def _layout_parts_on_bed(objects, gap=LAYOUT_GAP):
    """Place already-oriented parts in a row on the bed for the saved blend."""
    x_cursor = 0.0
    for obj in objects:
        mn = _world_bbox(obj)
        width = mn[1] - mn[0]
        obj.location.x += x_cursor - mn[0]
        obj.location.y -= (mn[2] + mn[3]) / 2
        obj.location.z -= mn[4]
        bpy.context.view_layer.update()
        _apply_transform(obj)
        x_cursor += width + gap
    print(f"LAYOUT: arranged {len(objects)} part(s) on bed with {gap:.1f} cm gap")


def _export_stl(obj, filepath, global_scale=None):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    scale = CM_TO_MM if global_scale is None else global_scale

    kwargs = dict(
        filepath=filepath,
        export_selected_objects=True,
        global_scale=scale,
        apply_modifiers=True,
        forward_axis="Y",
        up_axis="Z",
        ascii_format=False,
    )
    try:
        bpy.ops.wm.stl_export(**kwargs)
    except AttributeError:
        bpy.ops.export_mesh.stl(
            filepath=filepath,
            use_selection=True,
            use_mesh_modifiers=True,
            global_scale=scale,
            axis_forward="Y",
            axis_up="Z",
            use_ascii=False,
        )


def _write_manifest(exports, skipped, joins):
    os.makedirs(STL_DIR, exist_ok=True)
    lines = [
        "RGB MIDI Enclosure — print export",
        f"Generated: {datetime.now().isoformat(timespec='seconds')}",
        f"Source blend: {bpy.data.filepath or BLEND_SOURCE}",
        f"STL folder: {STL_DIR}",
        f"Units: millimeters (global_scale={CM_TO_MM} from cm scene)",
        "",
        "IMPORTANT",
        "- Each STL is pre-oriented for the print bed (bottom at Z=0, center near origin).",
        "- Import into the slicer as-is; no rotation should be needed.",
        f"- Parts {', '.join(EXPORT_SCENE_CM_PARTS)} also get a *_scene.stl at cm scale",
        "  (use that when importing back into the encloser.py Blender scene).",
        "- Joined parented snap tabs/receivers/posts into their root parts before export.",
        "- Logo plaques (Unicorn, Rainbow Keys, etc.) include a thin backing rect "
        "so all islands are one printable part.",
        "",
        f"Assembly joins performed: {joins}",
        "",
        "Heat-set inserts (M3)",
        INSERT_HARDWARE_NOTES.strip(),
        "",
        "Exported parts:",
    ]
    for name, stl_name, hint, verts, faces in exports:
        rot = PRINT_ORIENTATIONS.get(name, (0.0, 0.0, 0.0))
        rot_deg = ", ".join(f"{math.degrees(v):.0f}" for v in rot)
        lines.append(f"  {stl_name}")
        lines.append(f"    object: {name}  ({verts} verts, {faces} faces)")
        lines.append(f"    baked rotation (deg XYZ): {rot_deg}")
        lines.append(f"    print note: {hint}")
        lines.append("")

    if skipped:
        lines.append("Skipped (object missing):")
        for name in skipped:
            lines.append(f"  - {name}")
        lines.append("")

    lines.extend([
        "Typical print order",
        "  1. Shelves + plaques (flat, quick)",
        "  2. BoxBaseLid (incl. Pico bump) + power-bank door",
        "  3. Box base + power-bank bay (attach bay to box back after print)",
        "",
    ])

    with open(MANIFEST_PATH, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print(f"Wrote manifest: {MANIFEST_PATH}")


def run_export():
    print("=" * 50)
    print("RGB MIDI enclosure — export preparation")
    print("=" * 50)

    parts = EXPORT_PARTS
    if EXPORT_ONLY:
        only = set(EXPORT_ONLY)
        parts = tuple(p for p in EXPORT_PARTS if p[0] in only)
        missing = sorted(only - {p[0] for p in EXPORT_PARTS})
        if missing:
            print(f"EXPORT ERROR: EXPORT_ONLY names not in EXPORT_PARTS: {', '.join(missing)}")
        print(f"EXPORT only: {', '.join(p[0] for p in parts)}")

    _ensure_blend_loaded(tuple(p[0] for p in parts))
    _drop_non_print_objects()
    joins = _prepare_assemblies()

    exports = []
    skipped = []
    oriented = []
    for obj_name, stl_name, hint in parts:
        obj = bpy.data.objects.get(obj_name)
        if obj is None:
            if obj_name not in OPTIONAL_PARTS:
                print(f"EXPORT ERROR: required part missing: {obj_name}")
            else:
                print(f"EXPORT skip: optional part missing: {obj_name}")
            skipped.append(obj_name)
            continue
        if obj.type != "MESH":
            print(f"EXPORT skip: {obj_name} is not a mesh ({obj.type})")
            skipped.append(obj_name)
            continue
        min_verts = MIN_EXPORT_VERTS.get(obj_name, 1)
        if len(obj.data.vertices) < min_verts:
            print(
                f"EXPORT ERROR: {obj_name} has only {len(obj.data.vertices)} verts "
                f"(need >={min_verts}) — wrong scene? Run encloser.py.")
            skipped.append(obj_name)
            continue

        rotation = PRINT_ORIENTATIONS.get(obj_name, (0.0, 0.0, 0.0))
        _orient_for_print(obj, rotation=rotation, rest_on_bed=True, center_xy=True)
        oriented.append(obj)

        out_path = os.path.join(STL_DIR, stl_name)
        _export_stl(obj, out_path)
        min_tris = MIN_EXPORT_STL_TRIANGLES_BY_PART.get(
            obj_name, MIN_EXPORT_STL_TRIANGLES)
        _verify_stl(out_path, min_triangles=min_tris)
        if obj_name in EXPORT_SCENE_CM_PARTS:
            base, ext = os.path.splitext(stl_name)
            scene_name = f"{base}{EXPORT_SCENE_CM_SUFFIX}{ext}"
            scene_path = os.path.join(STL_DIR, scene_name)
            _export_stl(obj, scene_path, global_scale=1.0)
            _verify_stl(scene_path, min_triangles=min_tris)
            print(f"EXPORT {scene_name}  <- {obj_name}  (scene cm, Blender import)")
        verts, faces = _mesh_stats(obj)
        exports.append((obj_name, stl_name, hint, verts, faces))
        print(f"EXPORT {stl_name}  <- {obj_name}  ({verts} verts, {faces} faces)")

    if LAYOUT_PARTS_ON_BED and oriented:
        _layout_parts_on_bed(oriented)

    _write_manifest(exports, skipped, joins)

    if SAVE_PRINT_READY_BLEND:
        os.makedirs(os.path.dirname(BLEND_PRINT_READY), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=BLEND_PRINT_READY)
        print(f"Saved print-ready blend: {BLEND_PRINT_READY}")

    print("=" * 50)
    print(f"Done — {len(exports)} STL(s) in {STL_DIR}")
    print("=" * 50)
    return exports


if __name__ == "__main__":
    run_export()
