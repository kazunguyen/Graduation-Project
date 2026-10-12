import runpy, sys
from pathlib import Path
sys.argv.insert(1, "evaluate")
runpy.run_path(str(Path(__file__).resolve().parents[2] / "_shared" / "pipeline.py"), run_name="__main__")
