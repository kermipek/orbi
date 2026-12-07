"""`python -m maskot` ile başlatır (`--kontrol` kurulum denetimi için)."""
from __future__ import annotations

import sys

if "--kontrol" in sys.argv:
    from .selfcheck import run
    sys.exit(run(sys.argv[1:]))

from .app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
