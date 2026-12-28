"""Central project paths so the backend works from any current directory."""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = Path(os.getenv("EXC_PROJECT_ROOT", str(BACKEND_DIR.parent)))
FRONTEND_DIR = Path(os.getenv("EXC_FRONTEND_DIR", str(PROJECT_ROOT / "frontend")))
DATA_DIR = Path(os.getenv("EXC_DATA_DIR", str(PROJECT_ROOT / "data")))
XSD_DIR = Path(os.getenv("EXC_XSD_DIR", str(PROJECT_ROOT / "data" / "xsd")))
