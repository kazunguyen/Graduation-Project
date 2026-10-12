import runpy, sys
from pathlib import Path
sys.argv[1:1] = ["retrieve", "--variant", "v3", "--selector", "stratified", "--per-class", "1"]
runpy.run_path(str(Path(__file__).resolve().parents[2] / "_shared" / "pipeline.py"), run_name="__main__")
