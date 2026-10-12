"""Step 14.11 wrapper for the frozen Step 13 direct-flip implementation."""
from __future__ import annotations
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    upstream = root / "step_13_direct_flip_policy" / "src" / "apply_direct_flip_policy.py"
    raise SystemExit(subprocess.run([sys.executable, str(upstream), *sys.argv[1:]], check=False).returncode)
