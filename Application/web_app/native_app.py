"""Compatibility entry point for the native SIGNA desktop package."""
from pathlib import Path
import sys

APPLICATION = Path(__file__).resolve().parent.parent
if str(APPLICATION) not in sys.path:
    sys.path.insert(0, str(APPLICATION))

from desktop_app.main import *  # noqa: F401,F403,E402


if __name__ == "__main__":
    main()
