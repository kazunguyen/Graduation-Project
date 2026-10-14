"""Embed the maintained bundle loader and current small runtime in notebooks."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path


V3 = Path(__file__).resolve().parent
PREFIX_BEGIN = "# BEGIN EMBEDDED KAGGLE LOADER\n"
PREFIX_END = "# END EMBEDDED KAGGLE LOADER\n"


def main():
    bundle = V3 / "dist" / "ablation_v3_kaggle_bundle_v3.zip"
    payload_buffer = io.BytesIO()
    with zipfile.ZipFile(bundle) as source, zipfile.ZipFile(
        payload_buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as overlay:
        manifest = json.loads(source.read("bundle_manifest.json"))
        required_files = [item["path"] for item in manifest["files"]]
        for item in manifest["files"]:
            name = item["path"]
            if name.endswith(".py") or name.endswith("prompt_goc_v1_legacy.txt"):
                data = source.read("workspace/" + name)
                if hashlib.sha256(data).hexdigest() != item["sha256"]:
                    raise RuntimeError(f"Source bundle hash mismatch: {name}")
                info = zipfile.ZipInfo(name, (2026, 10, 14, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                overlay.writestr(info, data)
    payload = payload_buffer.getvalue()
    encoded = base64.b64encode(payload).decode("ascii")
    literal = "RUNTIME_OVERLAY_B64 = (\n" + "".join(
        f'    "{encoded[start:start + 100]}"\n' for start in range(0, len(encoded), 100)
    ) + ")\n"
    prefix = (
        PREFIX_BEGIN + (V3 / "kaggle_bundle_loader.py").read_text(encoding="utf-8")
        + "\n" + literal
        + f'RUNTIME_OVERLAY_SHA256 = "{hashlib.sha256(payload).hexdigest()}"\n'
        + "REQUIRED_BUNDLE_FILES = " + repr(required_files) + "\n"
        + PREFIX_END + "\n"
    )
    loading_block = '''    artifact_repo = kaggle_secret("ABLATION_V3_ARTIFACTS_REPO_ID")
    def download_artifact_bundle():
        if not artifact_repo:
            return None
        from huggingface_hub import hf_hub_download
        from huggingface_hub.errors import EntryNotFoundError
        for name in ("ablation_v3_kaggle_bundle_v3.zip", "ablation_v3_kaggle_bundle_v2.zip", "ablation_v3_kaggle_bundle.zip"):
            try:
                return Path(hf_hub_download(repo_id=artifact_repo, filename=name,
                    repo_type="dataset", token=hf_token or None))
            except EntryNotFoundError:
                continue
        raise FileNotFoundError(f"No compatible artifact bundle found in Hugging Face dataset {artifact_repo}")

    ROOT, runtime_install = prepare_kaggle_workspace(
        input_root=Path("/kaggle/input"),
        bundle_dir=Path("/kaggle/working/ablation_v3_bundle"),
        overlay_b64=RUNTIME_OVERLAY_B64,
        overlay_sha256=RUNTIME_OVERLAY_SHA256,
        required_files=REQUIRED_BUNDLE_FILES,
        download_bundle=download_artifact_bundle,
    )
    print("Artifact source:", runtime_install["source"])
    print("Data bundle:", runtime_install["bundle_version"], "(current runtime installed from notebook)")
'''
    fresh_import = '''runtime_module_path = ROOT / "Graduation-Project" / "Ablation_V3" / "ablation_v3_runner.py"
runtime_spec = importlib.util.spec_from_file_location("ablation_v3_notebook_runtime", runtime_module_path)
if runtime_spec is None or runtime_spec.loader is None:
    raise ImportError(f"Cannot load runtime: {runtime_module_path}")
runtime_module = importlib.util.module_from_spec(runtime_spec)
sys.modules[runtime_spec.name] = runtime_module
# Execute verified source so a previous imported runner/pycache cannot stay active.
exec(compile(runtime_module_path.read_text(encoding="utf-8"), str(runtime_module_path), "exec"), runtime_module.__dict__)
run_notebook = runtime_module.run_notebook'''
    for path in sorted(V3.glob("*/semantic_models_*.ipynb")):
        nb = json.loads(path.read_text(encoding="utf-8"))
        code = next(cell for cell in nb["cells"] if cell.get("cell_type") == "code")
        source = "".join(code["source"])
        failures = [
            {"cell": index, "output": out} for index, cell in enumerate(nb["cells"])
            for out in cell.get("outputs", []) if out.get("output_type") == "error"
        ]
        if failures:
            diagnostics = path.parent / "diagnostics"
            diagnostics.mkdir(exist_ok=True)
            (diagnostics / f"{path.stem}_downloaded_errors.json").write_text(
                json.dumps({"metadata": nb.get("metadata", {}), "errors": failures}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        if source.startswith(PREFIX_BEGIN):
            source = source[source.index(PREFIX_END) + len(PREFIX_END):].lstrip("\n")
        loading_starts = (
            '    input_root = Path("/kaggle/input")',
            '    candidates = sorted(Path("/kaggle/input")',
            '    artifact_repo = kaggle_secret("ABLATION_V3_ARTIFACTS_REPO_ID")',
        )
        start = next((source.index(anchor) for anchor in loading_starts if anchor in source), None)
        if start is None:
            raise RuntimeError(f"Cannot identify Kaggle input-loading block in {path}")
        end = source.index("\nelse:\n    candidate", start)
        source = source[:start] + loading_block + source[end:]
        if "from ablation_v3_runner import run_notebook" in source:
            source = source.replace("from ablation_v3_runner import run_notebook", fresh_import, 1)
        code["source"] = (prefix + source).splitlines(keepends=True)
        execution_cell = next(
            cell for cell in nb["cells"] if cell.get("cell_type") == "code"
            and "results = run_notebook(" in "".join(cell.get("source", []))
        )
        execution_cell["source"] = '''results = run_notebook(
    root=ROOT,
    dataset=DATASET,
    setting=SETTING,
    run_inference=RUN_INFERENCE,
)
for result in results:
    metrics = result.get("evaluation") or {}
    artifacts = result.get("artifacts") or {}
    print({
        "semantic_model": result.get("semantic_model_key"),
        "setting": result.get("setting"),
        "status": result.get("status"),
        "target_count": result.get("target_count"),
        "preparation_reused": result.get("preparation_reused", False),
        "mcc": metrics.get("mcc"),
        "balanced_accuracy": metrics.get("balanced_accuracy"),
        "prompts": artifacts.get("prompts"),
        "output": artifacts.get("responses"),
    })
'''.splitlines(keepends=True)
        for cell in nb["cells"]:
            cell.get("metadata", {}).pop("papermill", None)
            cell.get("metadata", {}).pop("execution", None)
            if cell.get("cell_type") == "code":
                cell["execution_count"] = None
                cell["outputs"] = []
        nb.get("metadata", {}).pop("papermill", None)
        kaggle = nb.setdefault("metadata", {}).setdefault("kaggle", {})
        kaggle.update({"isGpuEnabled": True, "isInternetEnabled": True})
        nb["cells"][0]["source"] = [
            f"# Ablation_V3 {path.parent.name}: {path.stem}\n", "\n",
            "Notebook chạy BGE-Code-v1 và CodeT5-base tuần tự; mặc định chỉ chuẩn bị embedding/retrieval/prompt, inference tắt.\n",
            "Gắn Dataset artifact bundle v1/v2/v3, bật Internet và GPU. Loader nhận ZIP hoặc bundle Kaggle đã bung, kể cả mount qua symlink.\n",
            "Runner và prompt đã sửa được nhúng trong notebook, tự cập nhật runtime sau khi kiểm tra hash dữ liệu; không cần upload lại bundle cũ chỉ vì sửa code.\n",
        ]
        path.write_text(json.dumps(nb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"Updated {path.relative_to(V3)}: embedded runtime {len(payload):,} bytes")


if __name__ == "__main__":
    main()
