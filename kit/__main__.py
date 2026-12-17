"""Entry point. ``kit.sh`` and ``install.sh`` run this file directly, with ``python -I``.

Started that way, Python does not put the current folder, PYTHONPATH or the
user's site-packages on the import path, so the only ``kit`` that can be
imported is the one this file belongs to. (``python -m kit`` would look in the
current folder first: run from a folder that holds something called ``kit``,
it would run that instead.)
"""

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from kit.cli import main
else:
    from .cli import main

sys.exit(main())
