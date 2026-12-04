"""Export only OLED_Bezel.stl — run inside Blender or:
  blender --background old/model/rgb_enclouser.blend --python export_bezel.py
"""
import os
import sys

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

import export_print

export_print.EXPORT_ONLY = ("OLED_Bezel",)
export_print.LAYOUT_PARTS_ON_BED = False
export_print.run_export()