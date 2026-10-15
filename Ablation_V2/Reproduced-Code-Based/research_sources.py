"""Read-only source inventory used while preparing the contracted reproductions."""
from pathlib import Path
import importlib.util
import sys
import os
import json
import subprocess

ROOT = Path(__file__).resolve().parents[3]
sys.stdout.reconfigure(encoding="utf-8")
print("DEPENDENCIES", {m: bool(importlib.util.find_spec(m)) for m in ("pypdf", "fitz", "torch", "transformers", "yaml", "numpy", "pyarrow", "Levenshtein")})
if "--encoder-smoke" in sys.argv:
    from reproduction_pipeline import Config,Pipeline
    pipe=Pipeline(Config(dataset='devign',split='validation',max_targets=1))
    targets,train=pipe.load_rows()
    vectors,meta=pipe.encode(targets[:1],train[:2])
    print('TECHNICAL ENCODER SMOKE ONLY',vectors.shape,meta['train']['device'],meta['targets']['sha256'])
elif "--wsl-encoder-smoke" in sys.argv:
    r=subprocess.run(['wsl.exe','-e','python3','-u','/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/Ablation_V2/Reproduced-Code-Based/research_sources.py','--encoder-smoke'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=240)
    print(r.stdout,r.stderr)
    sys.exit(r.returncode)
elif "--refs" in sys.argv:
    from pypdf import PdfReader
    for page in PdfReader(next((ROOT/'GRACE-original-code').glob('*.pdf'))).pages[-3:]:
        text=page.extract_text()
        lines=text.splitlines()
        for i,line in enumerate(lines):
            if '2021a' in line or 'SimSBT' in line:
                print('\n'.join(lines[max(0,i-2):i+7]))
elif "--candidate-smoke" in sys.argv:
    from reproduction_pipeline import Config,Pipeline
    for dataset in ('devign','reveal'):
        pipe=Pipeline(Config(dataset=dataset,split='test'))
        pipe.output=pipe.output.parent/'technical_smoke'
        targets,train=pipe.load_rows()
        candidates=pipe.candidates(targets[:1],train)
        print(dataset,candidates[0]['origin'],len(candidates[0]['initial_candidate_ids']))
        partial=pipe.output.parent/'test'/'retrieval'/'common_candidates.jsonl'
        if partial.is_file() and not (partial.parents[1]/'run_manifest.json').exists():
            from reproduction_pipeline import read_jsonl
            if len(read_jsonl(partial))==1:
                partial.unlink()
elif "--common" in sys.argv:
    path=ROOT/'Graduation-Project/Grace-with-filters-v2/[src]/_shared/delta_common.py'
    print('\n'.join(path.read_text(encoding='utf-8').splitlines()[195:245]))
elif "--joern-smoke" in sys.argv:
    from reproduction_pipeline import Config, Pipeline
    pipe=Pipeline(Config(dataset="devign",split="test"))
    targets,_=pipe.load_rows()
    approved,_=pipe.graph_sources(targets[:1])
    f=pipe.graph_feature(targets[0],approved)
    print({k:len(v) if isinstance(v,list) else v for k,v in f.items() if k in ('nodes','edges','simsbt','edge_types','binary_reused')})
elif "--deps" in sys.argv:
    print("PYTHON", sys.executable)
    print({m:bool(importlib.util.find_spec(m)) for m in ("torch", "transformers", "yaml", "numpy", "pyarrow", "Levenshtein", "sklearn", "tree_sitter")})
elif "--legacy" in sys.argv:
    for path in [ROOT / "Grace-Paper-Based" / "runs" / "v1-devign", ROOT / "Grace-Paper-Based" / "runs" / "v1-reveal"]:
        print("FILES", path, [p.name for p in path.iterdir() if p.is_file()])
        for nbpath in path.glob("*.ipynb"):
            for i,cell in enumerate(json.loads(nbpath.read_text(encoding="utf-8"))["cells"]):
                s = "".join(cell.get("source", []))
                if cell["cell_type"] == "code" and any(x in s for x in ("train_vecs", "codet5_cache", "train_data =", "train_test_split", "TSNE", "get_sbt")):
                    print(nbpath.name, i, s[:14000])
elif "--runtime" in sys.argv:
    for args in [
        ["wsl.exe", "-e", "sh", "-lc", "ls -d /home/yungn/*venv* /home/yungn/*/*venv* /home/yungn/.venv* /home/yungn/.venvs/* 2>/dev/null; /home/yungn/tools/joern/y/joern-cli/joern --version"],
        ["wsl.exe", "-e", "python3", "/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/Ablation_V2/Reproduced-Code-Based/research_sources.py", "--deps"],
    ]:
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
        print(r.stdout, r.stderr)
elif "--assets" in sys.argv:
    names = [
        "Graduation-Project/Ablation_V2/Devign/Code-CPG/devign_test_reextracted/graphs.jsonl",
        "Graduation-Project/Ablation_V2/Reveal/Code-CPG/reveal_test_full/graphs.jsonl",
        "Graduation-Project/GRACE-with-filters/step_07_grace_staged/input/step03/simsbt.jsonl",
        "Graduation-Project/GRACE-with-filters/step_07_grace_staged/input/step03/manifest_order.jsonl",
        "Graduation-Project/Grace-with-filters-v2/[CONTRACT]/datasets/dataset_manifest.json",
    ]
    for name in names:
        path = ROOT / name
        print("\n", name)
        with path.open(encoding="utf-8") as f:
            row = json.loads(next(f)) if path.suffix == ".jsonl" else json.load(f)
        if path.suffix == ".jsonl":
            print({k: (str(v)[:220] if isinstance(v, (str, list, dict)) else v) for k,v in row.items()})
        else:
            print(str(row)[:6000])
    import numpy as np
    for path in (ROOT / "Grace-Paper-Based" / "runs").glob("*/codet5_cache.npz"):
        z = np.load(path, allow_pickle=False)
        print(path, [(key, z[key].shape, str(z[key].dtype)) for key in z.files])
elif "--render" in sys.argv:
    import fitz
    doc = fitz.open(next((ROOT / "GRACE-original-code").glob("*.pdf")))
    out = ROOT / "tmp" / "pdfs"
    out.mkdir(parents=True, exist_ok=True)
    for i in (3, 4):
        doc[i].get_pixmap(matrix=fitz.Matrix(1.5, 1.5)).save(out / f"grace-page-{i+1}.png")
elif "--paper" in sys.argv:
    from pypdf import PdfReader
    for i, page in enumerate(PdfReader(next((ROOT / "GRACE-original-code").glob("*.pdf"))).pages):
        if i in (6,):
            print(f"\nPAGE {i + 1}\n{page.extract_text()}")
else:
    for base, dirs, files in os.walk(ROOT / "Graduation-Project"):
        dirs[:] = [d for d in dirs if d not in ("cpg", ".git", "node_modules", ".venv", "inference", "prompts", "test", "validation", "hf", "legacy", "log")]
        for name in files:
            if any(s in name.lower() for s in ("simsbt", "codet5", "embedding", "vector", "manifest")):
                path = Path(base) / name
                print(path.relative_to(ROOT), path.stat().st_size)
