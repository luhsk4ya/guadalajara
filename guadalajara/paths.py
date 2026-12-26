import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR)) if FROZEN else APP_DIR
ASSETS_DIR = BUNDLE_DIR / "assets"
PROFILES_DIR = APP_DIR / "profiles"
LOG_PATH = APP_DIR / "guadalajara.log"
