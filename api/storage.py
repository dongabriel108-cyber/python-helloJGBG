"""Server-owned storage directory; tests set a separate temporary directory."""
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("OBSERVADOR_DATA_DIR") or Path(__file__).resolve().parent.parent / "data").resolve()
