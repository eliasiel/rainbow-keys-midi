# rshell wrapper that fixes Python 3.10+ collections.Callable break
import collections
import collections.abc

if not hasattr(collections, "Callable"):
    collections.Callable = collections.abc.Callable

import sys
from pathlib import Path

# Force rshell CLI
sys.argv = [
    "rshell",
    "-p",
    sys.argv[1] if len(sys.argv) > 1 else "COM3",
    "-b",
    "115200",
    "--buffer-size",
    "512",
] + (sys.argv[2:] if len(sys.argv) > 2 else [])

from rshell.command_line import main

main()
