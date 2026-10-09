import os, runpy, sys
from pathlib import Path
root = Path(__file__).resolve().parents[3]; os.environ["GRACE_PROJECT_ROOT"] = str(root)
sys.argv.insert(1, "evaluate")
runpy.run_path(str(root.parent / "GRACE_V3_EnhancedV1_Contracted" / "[src]" / "_shared" / "pipeline.py"), run_name="__main__")
