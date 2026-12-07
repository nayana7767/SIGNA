"""Compatibility entry point for the native SIGNA desktop package."""
from pathlib import Path
import sys

APPLICATION = Path(__file__).resolve().parent.parent
DESKTOP_ROOT = APPLICATION.parent / "desktop"
if str(DESKTOP_ROOT) not in sys.path:
    sys.path.insert(0, str(DESKTOP_ROOT))

from desktop_app.main import *  # noqa: F401,F403,E402


if __name__ == "__main__":
    main()
