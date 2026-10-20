"""Offline checks: resume/cache, exact cohort merge, failures and notebook structure."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ast
import gzip
import hashlib
import json
import os
import tempfile
import sys
import runtime as rt


def dump_rows(path, records):
    with gzip.open(path, "wt", encoding="utf8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")


def offline_integration():
    if os.name != "nt":
        assert rt.local_path(r"C:\MY-FILES\example.json") == Path("/mnt/c/MY-FILES/example.json")
        assert rt.local_path(r"D:\JUNIOR\example.json") == Path("/mnt/d/JUNIOR/example.json")
        assert rt.local_path(r"bundles\example.gz") == Path("bundles/example.gz")
    else:
        assert rt.local_path("/mnt/d/JUNIOR/example.json") == Path("D:/JUNIOR/example.json")
    with tempfile.TemporaryDirectory(prefix="offline_check_", dir=rt.HERE) as tmp:
        root = Path(tmp)
        assert root.resolve().parent == rt.HERE.resolve()
        parts = {"prefix": "Instruction\n", "target": "target" * 50, "graph": "graph" * 60,
                 "labels": ["Vulnerable"], "demos": ["demo" * 20], "tail": "\n0 or 1", "byte_bound": True}
        full, _ = rt.fit_prompt(parts, 24000)
        record = {"record_id": "x:0", "code_sha256": "h0", "old_prompt_sha256": "old0", "old_prompt_chars": 100,
                  "old_context_limit": 100, "full_prompt_chars": len(full), "old_loss_fraction": .6, "parts": parts}
        bundle = root / "selected.gz"
        dump_rows(bundle, [record])
        oldrows = [{"record_id": "x:0", "code_sha256": "h0", "response": {"raw_response": "1", "request_status": "ok", "model": "old"}},
                   {"record_id": "x:1", "code_sha256": "h1", "response": {"raw_response": "1", "request_status": "ok", "model": "old"}}]
        baseline = root / "baseline.gz"
        dump_rows(baseline, oldrows)
        labels = root / "labels.jsonl"
        labels.write_text('\n'.join(json.dumps({"record_id": f"x:{i}", "code_sha256": f"h{i}", "label": i}) for i in range(2)), encoding="utf8")
        arm = {"key": "a", "title": "offline fixture", "bundle": "selected.gz", "bundle_sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
               "baseline_bundle": "baseline.gz", "labels_path": str(labels), "cohort_n": 2, "benchmark_scope": "test"}
        second = {**arm, "key": "b"}
        rt.save_json(root / "manifest.json", {"arms": [arm, second]})
        cfg = {"identity": {"model": "fake", "provider": "FPT AI Factory", "base_url": "offline"}, "context_limit": 24000,
               "graph_limit": {"graph_nodes_max": 40, "graph_edges_max": 80}, "threshold": .3, "workers": 2,
               "inference": {"temperature": 0, "seed": 42, "max_tokens": 256, "retry_policy": "max_attempts=2; exponential_backoff=1s..1s"}, "output_root": str(root / "results")}
        class FakeClient:
            calls = 0
            fail_all = False
            def __init__(self, settings):
                self.models = self
            def generate_content(self, **kwargs):
                FakeClient.calls += 1
                if FakeClient.fail_all or FakeClient.calls == 1:
                    raise TimeoutError("offline fixture")
                return SimpleNamespace(text="reason\n0")
            def close(self):
                pass
        provider = SimpleNamespace(load_fpt_settings=lambda: {"api_key": "offline-fixture"}, fpt_identity=lambda s: cfg["identity"], FPTClient=FakeClient)
        original = baseline.read_bytes()
        with patch.object(rt, "HERE", root), patch.object(rt, "load_module", return_value=provider), patch.object(rt.time, "sleep"):
            rt.run_arm("a", cfg)
            report = rt.benchmark_arm("a", cfg)
            assert FakeClient.calls == 2, "Retry must recover one transient failure"
            assert report["after_full_cohort"]["fp"] == 0 and report["after_full_cohort"]["tp"] == 1
            assert report["before_full_cohort"]["fp"] == 1
            assert report["mixed_models"]
            rt.run_arm("a", cfg)
            rt.run_arm("b", cfg)
            assert FakeClient.calls == 2, "Resume and identical prompts in another arm must reuse cache"
            cfg["identity"] = {**cfg["identity"], "model": "fake-failed"}
            FakeClient.fail_all = True
            rt.run_arm("a", cfg)
            failed = rt.benchmark_arm("a", cfg)
            assert FakeClient.calls == 4, "Changing model must invalidate request cache"
            assert failed["after_full_cohort"]["invalid"] == 1, "Failed replacement must not fall back to old success"
        assert baseline.read_bytes() == original, "Original benchmark snapshot must remain unchanged"
        torn = root / "torn.jsonl"
        torn.write_bytes(b'{"ok":1}\n{"partial":')
        assert rt._read_checkpoint(torn) == [{"ok": 1}]
        assert torn.read_bytes() == b'{"ok":1}\n'
        print("OFFLINE INTEGRATION PASSED")


def verify_prepared():
    import nbformat
    manifest = rt.read_json(rt.HERE / "manifest.json")
    cfg = rt.settings()
    selected = 0
    label_hashes = {}
    priority = [(-a["mean_loss_selected"], -a["selected_n"], a["title"]) for a in manifest["arms"]]
    assert priority == sorted(priority)
    for arm in manifest["arms"]:
        baseline = list(rt.rows(rt.HERE / arm["baseline_bundle"]))
        if arm["labels_path"] not in label_hashes:
            label_hashes[arm["labels_path"]] = {r["record_id"]: r["code_sha256"] for r in rt.rows(arm["labels_path"])}
        assert all(label_hashes[arm["labels_path"]].get(r["record_id"]) == r["code_sha256"] for r in baseline)
        assert len(baseline) == arm["cohort_n"]
        assert len({r["record_id"] for r in baseline}) == len(baseline)
        prompts = list(rt.prepared_prompts(arm, cfg))
        assert len(prompts) == arm["selected_n"]
        cohort = {r["record_id"] for r in baseline}
        for p in prompts:
            assert p["record_id"] in cohort
            assert p["old_loss_fraction"] > .3
            assert len(p["prompt"].encode()) <= cfg["context_limit"]
            assert rt.digest(p["prompt"]) == p["prepared_prompt_sha256"]
            assert p["prompt"] == p["prepared_prompt"]
            assert "\n\n### OUTPUT CONTRACT" in p["prompt"]
        selected += len(prompts)
    path = rt.HERE.parent / "Selective_Context_Rerun_H1_H2_H3.ipynb"
    nb = nbformat.read(path, as_version=4)
    nbformat.validate(nb)
    assert nb.cells[0].cell_type == "code"
    code = [c for c in nb.cells if c.cell_type == "code"]
    assert len(code) == 1 + 2 * len(manifest["arms"])
    for cell in code:
        ast.parse(cell.source)
        assert cell.execution_count is None and not cell.outputs
    for i, arm in enumerate(manifest["arms"]):
        assert "rerun.run_arm(" in code[1 + 2 * i].source and arm["key"] in code[1 + 2 * i].source
        assert "rerun.benchmark_arm(" in code[2 + 2 * i].source and arm["key"] in code[2 + 2 * i].source
    # First cell must work without making any network request.
    # Simulate an unrelated module cached by a previously used notebook/kernel.
    unrelated_runtime = SimpleNamespace(unrelated=True)
    namespace = {}
    with patch.dict(sys.modules, {"runtime": unrelated_runtime}), patch("urllib.request.urlopen", side_effect=AssertionError("Unexpected network request")):
        for _ in range(2):
            exec(compile(code[0].source, str(path), "exec"), namespace)
            assert Path(namespace["rerun"].__file__).resolve() == (rt.HERE / "runtime.py").resolve()
            assert callable(namespace["rerun"].settings)
            assert sys.modules["runtime"] is unrelated_runtime
    result = {"platform": sys.platform, "python": sys.version.split()[0], "arms": len(manifest["arms"]), "selected_prompts_verified": selected,
              "notebook_cells": len(nb.cells), "offline_integration": "passed", "api_calls": 0}
    rt.save_json(rt.HERE / "validation.json", result)
    print(json.dumps(result))


if __name__ == "__main__":
    offline_integration()
    verify_prepared()
