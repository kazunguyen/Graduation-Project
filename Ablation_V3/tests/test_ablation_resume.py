import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import types
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import Mock, patch


V3 = Path(__file__).resolve().parents[1]


def load_runner():
    spec = importlib.util.spec_from_file_location("resume_runner_test", V3 / "ablation_v3_runner.py")
    runner = importlib.util.module_from_spec(spec)
    # Recovery is deliberately independent of tensor/numeric operations.
    with patch.dict(sys.modules, {"numpy": types.ModuleType("numpy")}):
        spec.loader.exec_module(runner)
    return runner


@dataclass
class Config:
    root: Path
    dataset: str
    split: str = "test"
    workers: int = 1
    run_inference: bool = False
    max_targets: object = None


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="v3_resume_test_", dir=V3 / "dist")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.runner = load_runner()
        self.paths = {}
        for name in ("targets", "labels", "cpg", "graphverb", "prompt_template", "gepa_instruction", "gepa_manifest", "shared_contract", "test_manifest"):
            path = self.root / "data" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("frozen instruction", encoding="utf-8")
            self.paths[name] = path
        self.paths["contract"] = self.root / "data"
        (self.paths["contract"] / "prompt_goc_v1_legacy.txt").write_text("frozen instruction", encoding="utf-8")
        self.targets = [{"record_id": "target:1", "code_sha256": self.runner._digest("int f() {}"), "code": "int f() {}"}]
        self.base = types.SimpleNamespace(
            PipelineConfig=Config, paths=lambda config: self.paths,
            retrieve_one=None, run_prompts=None, RETRIEVAL_SCHEMA_VERSION="original", write_json=None,
            load_contract=lambda config, paths: ({}, {}), read_jsonl=lambda path: self.targets,
            validate_target_rows=lambda rows, config: None,
            load_contract_train_rows=Mock(side_effect=AssertionError("Training must not load during recovery")),
            run_pipeline=Mock(side_effect=AssertionError("Pipeline must not rerun during recovery")),
        )

    def prepared(self, output, dataset, setting, model):
        demos = [{"record_id": f"train:{i}", "code": f"int demo_{i}() {{}}", "label": label} for i, label in enumerate((1, 1, 0, 0) if setting == "all_on" else (1,))]
        retrieval = {
            "record_id": "target:1", "code_sha256": self.targets[0]["code_sha256"],
            "retrieval_schema_version": f"ablation_v3_{dataset}_{setting}_{model}_v1", "selected_demos": demos,
        }
        prompt = {
            "record_id": "target:1", "code_sha256": self.targets[0]["code_sha256"],
            "prompt": "frozen instruction\nint f() {}", "selected_demos": demos, "security_cot": setting == "all_on",
        }
        prompt["prompt_sha256"] = self.runner._digest(prompt["prompt"])
        for directory, name, row in (("retrieval", "retrievals.jsonl", retrieval), ("prompts", "prompts.jsonl", prompt)):
            path = output / directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")

    def test_recovery_without_a_manifest_skips_train_and_models_for_all_four_arms(self):
        for dataset in ("devign", "reveal"):
            for setting in ("all_on", "all_off"):
                root = self.root / f"{dataset}_{setting}"
                runtime = root / "Graduation-Project/Ablation_V3"
                for model in ("bge_code_v1", "codet5_base"):
                    self.prepared(runtime / dataset.capitalize() / "outputs" / setting / model / "test", dataset, setting, model)
                with patch.object(self.runner, "_model_module", return_value=self.base), patch.object(
                    self.runner, "_ensure_embeddings", side_effect=AssertionError("No model may be loaded")
                ), patch.dict("os.environ", {"ALLOW_TEST_AFTER_FREEZE": "1"}):
                    results = self.runner.run_notebook(root, dataset, setting, False, self.root / "empty_inputs")
                self.assertEqual(len(results), 2)
                self.assertTrue(all(row["preparation_reused"] for row in results))
                self.assertTrue(all(row["evaluation"] is None for row in results))
                self.assertTrue(all(Path(row["artifacts"]["prompts"]).is_file() for row in results))
                self.base.load_contract_train_rows.assert_not_called()

    def test_saved_notebook_output_is_restored_to_new_workspace(self):
        saved = self.root / "input/notebooks/user/old_run/workspace/Graduation-Project/Ablation_V3"
        for model in ("bge_code_v1", "codet5_base"):
            self.prepared(saved / "Reveal/outputs/all_off" / model / "test", "reveal", "all_off", model)
        with patch.object(self.runner, "_model_module", return_value=self.base), patch.dict(
            "os.environ", {"ALLOW_TEST_AFTER_FREEZE": "1"}
        ):
            results = self.runner.run_notebook(self.root / "new_workspace", "reveal", "all_off", False, self.root / "input")
        self.assertTrue(all(row["preparation_reused"] for row in results))
        self.assertTrue(all("new_workspace" in row["artifacts"]["prompts"] for row in results))
        self.base.load_contract_train_rows.assert_not_called()

    def test_incomplete_or_changed_prompt_is_not_reused(self):
        output = self.root / "incomplete"
        self.prepared(output, "devign", "all_on", "bge_code_v1")
        path = output / "prompts/prompts.jsonl"
        row = json.loads(path.read_text(encoding="utf-8"))
        row["prompt"] += "modified"
        path.write_text(json.dumps(row) + "\n", encoding="utf-8")
        ready, reason = self.runner._prepared_artifacts_ready(output, self.paths, self.targets, "devign", "all_on", "bge_code_v1")
        self.assertFalse(ready)
        self.assertIn("hash", reason)

    def test_result_cells_handle_none_evaluation_and_artifacts(self):
        for path in V3.glob("*/semantic_models_*.ipynb"):
            nb = json.loads(path.read_text(encoding="utf-8"))
            code = next("".join(c["source"]) for c in nb["cells"] if c.get("cell_type") == "code" and "results = run_notebook(" in "".join(c["source"]))
            fake_run = Mock(return_value=[{"evaluation": None, "artifacts": None, "status": "prepared_before_inference"}])
            scope = {"run_notebook": fake_run, "ROOT": self.root, "DATASET": "reveal", "SETTING": "all_on", "RUN_INFERENCE": False}
            with contextlib.redirect_stdout(io.StringIO()):
                exec(compile(code, str(path), "exec"), scope)
            fake_run.assert_called_once()

    def test_devign_preparation_can_write_manifest_after_releasing_targets(self):
        path = V3.parent / "Ablation_V2/Devign/Ablations/Full-cai-tien/full_cai_tien_pipeline.py"
        spec = importlib.util.spec_from_file_location("devign_target_lifetime_test", path)
        base = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {spec.name: base}):
            spec.loader.exec_module(base)
        paths = dict(self.paths, output=self.root / "prepared")
        (paths["contract"] / "devign_ablation_contract.yaml").write_text("contract", encoding="utf-8")
        config = base.PipelineConfig(root=self.root, dataset="devign", split="test", run_inference=False)
        patches = {
            "paths": Mock(return_value=paths), "load_contract": Mock(return_value=({}, {})),
            "read_jsonl": Mock(side_effect=lambda path: self.targets if path == paths["targets"] else [{"record_id": "target:1"}]),
            "validate_target_rows": Mock(), "validate_fixed_test_manifest": Mock(return_value={}),
            "audit_graphs": Mock(return_value=({}, {})), "retrieval_artifact_complete": Mock(return_value=False),
            "load_contract_train_rows": Mock(return_value=[]),
            "run_retrieval": Mock(return_value=self.root / "retrievals.jsonl"),
            "run_prompts": Mock(return_value=self.root / "prompts.jsonl"),
        }
        with patch.multiple(base, **patches), patch.dict("os.environ", {"ALLOW_TEST_AFTER_FREEZE": "1"}), contextlib.redirect_stdout(io.StringIO()):
            manifest = base.run_preparation(config)
        self.assertEqual(manifest["target_count"], 1)
        self.assertEqual(manifest["status"], "prepared_before_inference")


if __name__ == "__main__":
    unittest.main()
