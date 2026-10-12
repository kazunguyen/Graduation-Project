"""Step 14.08 wrapper for the preserved resumable four-shard Vertex caller."""
from __future__ import annotations
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    upstream = root / "step_07_grace_staged" / "src" / "run_llm_parallel.py"
    raise SystemExit(subprocess.run([sys.executable, str(upstream), *sys.argv[1:]], check=False).returncode)
