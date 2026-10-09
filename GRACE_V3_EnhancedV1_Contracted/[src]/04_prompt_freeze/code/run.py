import runpy, sys
from pathlib import Path
sys.argv[1:1] = ["prompts", "--variant", "v3", "--graph-view", "raw", "--selector", "stratified"]
runpy.run_path(str(Path(__file__).resolve().parents[2] / "_shared" / "pipeline.py"), run_name="__main__")
