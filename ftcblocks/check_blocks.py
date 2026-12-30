"""Checks a project's ftc-blocks.json. Agents run it by its path, because the app may not be installed as a package."""

import sys
from pathlib import Path

sys.path[0] = str(Path(__file__).resolve().parents[1])   # this folder has modules with common names, such as config

from ftcblocks.check import check   # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows may not know every letter
lines, good = check(Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve())
print("\n".join(lines))
sys.exit(not good)
