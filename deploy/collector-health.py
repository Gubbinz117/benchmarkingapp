"""Health check for the collector: its loop has gone round in the last 45 minutes."""

import os
import sys
import time
from pathlib import Path

alive = Path(os.environ["DATA_DIR"]) / "alive"
sys.exit(0 if alive.exists() and time.time() - alive.stat().st_mtime < 45 * 60 else 1)
