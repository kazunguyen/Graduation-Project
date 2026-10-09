import os, runpy, sys
from pathlib import Path
root = Path(__file__).resolve().parents[3]; os.environ["GRACE_PROJECT_ROOT"] = str(root)
graph_view = os.environ.get("GRACE_GRAPH_VIEW", "verbalized_slice")
selector = os.environ.get("GRACE_SELECTOR", "mmr")
sys.argv[1:1] = ["prompts", "--variant", "v4", "--graph-view", graph_view, "--selector", selector]
runpy.run_path(str(root.parent / "GRACE_V3_EnhancedV1_Contracted" / "[src]" / "_shared" / "pipeline.py"), run_name="__main__")
