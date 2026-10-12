import os, runpy, sys
from pathlib import Path
root = Path(__file__).resolve().parents[3]; os.environ["GRACE_PROJECT_ROOT"] = str(root)
selector = os.environ.get("GRACE_SELECTOR", "mmr")
per_class = os.environ.get("GRACE_PER_CLASS", "2")
sys.argv[1:1] = ["retrieve", "--variant", "v4", "--selector", selector, "--per-class", per_class]
runpy.run_path(str(root.parent / "GRACE_V3_EnhancedV1_Contracted" / "[src]" / "_shared" / "pipeline.py"), run_name="__main__")
