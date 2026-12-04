"""
M3 brass heat-set insert hardware — single source for encloser.py and export_print.py.

All blind insert bores and M3 screw clearance holes in the enclosure derive from these mm
constants (converted to cm in encloser.py).
"""

# --- Nominal spec (mm). Change only here. ---
INSERT_HARDWARE_M3_INSERT_OD_MM = 4.2
INSERT_HARDWARE_M3_BORE_DIA_MM = 4.1
INSERT_HARDWARE_M3_BORE_DEPTH_MM = 5.5
INSERT_HARDWARE_M3_SCREW_CLEAR_DIA_MM = 3.4
INSERT_HARDWARE_M3_POST_OD_MM = 8.0

BORE_SPEC = (INSERT_HARDWARE_M3_BORE_DIA_MM, INSERT_HARDWARE_M3_BORE_DEPTH_MM)


def bore_dia_cm():
    return INSERT_HARDWARE_M3_BORE_DIA_MM / 10.0


def bore_depth_cm():
    return INSERT_HARDWARE_M3_BORE_DEPTH_MM / 10.0


def screw_clear_dia_cm():
    return INSERT_HARDWARE_M3_SCREW_CLEAR_DIA_MM / 10.0


# (feature id, count, part STL, blind bore vs clearance, notes)
M3_INSERT_BORE_SITES = (
    ("box_corner_posts", 4, "BoxBase", "Blind bore in fused corner post, heat-set from inside."),
    ("wall_ledges_keypad", 4, "WallLedges", "One bore per bracket, from top face."),
    ("wall_ledges_elec", 4, "WallLedges", "Same bore as keypad ledges (lower height)."),
    ("power_bank_bay_rear", 4, "PowerBankBay", "Blind pockets in bay rear wall (no bosses)."),
    ("pico_lid_flange", 4, "BoxBaseLid", "Only if PICO_COVER_FUSE_TO_LID is False and PICO_COVER_SCREWS."),
)

M3_SCREW_CLEARANCE_SITES = (
    ("lid_corners", 4, "BoxBaseLid", "Through lid into corner post inserts."),
    ("top_elec_shelf", 4, "TopElecShelf", "Into wall ledges at keypad height."),
    ("bottom_elec_shelf", 4, "BottomElecShelf", "Into wall ledges at electronics height."),
    ("power_bank_box_back", 4, "BoxBase", "Through main box rear into bay inserts."),
    ("pico_cover", 4, "PicoCover", "Only if separate Pico cover + PICO_COVER_SCREWS."),
)


def count_insert_bores(include_pico_lid=False):
    n = 4 + 8 + 4  # corners + ledges + power bank
    if include_pico_lid:
        n += 4
    return n


def spec_table_markdown():
    return (
        "| Item | Specification |\n"
        "|---|---|\n"
        f"| **Insert (nominal)** | M3 brass heat-set, **{INSERT_HARDWARE_M3_INSERT_OD_MM:.1f} mm OD** |\n"
        f"| **Print bore diameter** | **{INSERT_HARDWARE_M3_BORE_DIA_MM:.1f} mm** |\n"
        f"| **Blind bore depth** | **{INSERT_HARDWARE_M3_BORE_DEPTH_MM:.1f} mm** |\n"
        f"| **M3 screw clearance** | **{INSERT_HARDWARE_M3_SCREW_CLEAR_DIA_MM:.1f} mm diameter** |\n"
    )


def insert_hardware_print_notes():
    d, depth = BORE_SPEC
    lines = [
        "Heat-set insert hardware (verify against your insert datasheet before printing)",
        "",
        "  Nominal spec (see m3_hardware.py — single source):",
        f"    Insert OD:          {INSERT_HARDWARE_M3_INSERT_OD_MM:.1f} mm",
        f"    Print bore:         {d:.1f} mm diameter x {depth:.1f} mm blind depth",
        f"    M3 screw clearance: {INSERT_HARDWARE_M3_SCREW_CLEAR_DIA_MM:.1f} mm diameter",
        "",
        "  Blind insert bores (all use the same print bore x depth):",
        "    4  BoxBase corner posts — press insert from inside, screw lid from outside.",
        "    8  WallLedges brackets (4 keypad height + 4 elec height) — heat-set from top.",
        "    4  PowerBankBay rear wall — heat-set from inside bay; screw through BoxBase back.",
        "    4  BoxBaseLid Pico flange (optional) — only if using separate PicoCover + screws.",
        "",
        "  M3 clearance through-holes (screw shank, not threaded):",
        "    4  BoxBaseLid corners → corner post inserts.",
        "    4  TopElecShelf + 4 BottomElecShelf → wall ledge inserts.",
        "    4  BoxBase rear → power-bank bay inserts.",
        "    4  PicoCover (optional) → lid flange inserts.",
        "",
        "  Wall ledges (separate WallLedges STL when KEYPAD_LEDGE_PRINT_SEPARATE):",
        f"    14 x 12 x 9 mm pad; bore {d:.1f} x {depth:.1f} mm from top.",
        "    Glue to ~0.8 mm guide pockets on BoxBase inner front/back walls (8 sites).",
        "",
        "  Full reference: M3_HARDWARE.md in the project root.",
    ]
    return "\n".join(lines)


def mechanical_summary_lines(
    *,
    lid_corner_holes=True,
    elec_shelf=True,
    power_bank_mount=True,
    pico_cover_screws=False,
):
    d, depth = BORE_SPEC
    bore = f"{d:.1f} x {depth:.1f} mm"
    clr = f"{INSERT_HARDWARE_M3_SCREW_CLEAR_DIA_MM:.1f} mm"
    n_bore = count_insert_bores(include_pico_lid=pico_cover_screws)
    parts = [
        f"M3 hardware: insert OD {INSERT_HARDWARE_M3_INSERT_OD_MM:.1f} mm, "
        f"print bore {bore}, clearance {clr}",
        f"  insert bores: {n_bore} total (4 corner + 8 ledge + 4 power-bank"
        + (" + 4 Pico lid" if pico_cover_screws else "")
        + ")",
    ]
    if lid_corner_holes:
        parts.append("  lid: 4x corner clearance holes → post inserts")
    if elec_shelf:
        parts.append("  shelves: 4x TopElecShelf + 4x BottomElecShelf clearance → ledge inserts")
    else:
        parts.append("  shelves: 4x TopElecShelf clearance → ledge inserts")
    if power_bank_mount:
        parts.append("  power-bank: 4x bay bores + 4x BoxBase back clearance")
    if pico_cover_screws:
        parts.append("  Pico: 4x cover clearance + 4x lid bores")
    return parts
