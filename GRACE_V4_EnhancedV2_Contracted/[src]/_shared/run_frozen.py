"""V4 entry point for the shared frozen-run executor."""
from __future__ import annotations

import os
import runpy
from pathlib import Path

HERE = Path(__file__).resolve()
PROJECT_ROOT = HERE.parents[2]
os.environ["GRACE_PROJECT_ROOT"] = str(PROJECT_ROOT)
V3_EXECUTOR = PROJECT_ROOT.parent / "GRACE_V3_EnhancedV1_Contracted" / "[src]" / "_shared" / "run_frozen.py"
runpy.run_path(str(V3_EXECUTOR), run_name="__main__")
