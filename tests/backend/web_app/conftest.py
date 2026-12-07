from pathlib import Path
import sys


REPO = Path(__file__).resolve().parents[3]
for path in (REPO / "backend" / "web_app", REPO / "ml" / "isl_core"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
