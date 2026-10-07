"""Step 14.05 wrapper for the preserved resumable GraphVerb implementation."""
from __future__ import annotations
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    upstream = root / "step_07_grace_staged" / "src" / "extract_graphverb_parallel.py"
    raise SystemExit(subprocess.run([sys.executable, str(upstream), *sys.argv[1:]], check=False).returncode)
