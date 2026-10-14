import ast
import base64
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path


V3 = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("bundle_loader_tested", V3 / "kaggle_bundle_loader.py")
LOADER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LOADER)


def fixture_bundle(root, version=2):
    data = b"frozen data\n"
    relative = "Graduation-Project/frozen/targets.jsonl"
    path = root / "workspace" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    manifest = {
        "bundle_version": f"ablation_v3_kaggle_bundle_v{version}",
        "files": [{"path": relative, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}],
    }
    (root / "bundle_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return relative


def fixture_overlay():
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("Graduation-Project/runtime.py", "CURRENT = True\n")
        archive.writestr("Graduation-Project/legacy_prompt.txt", "restored legacy prompt\n")
    raw = content.getvalue()
    return base64.b64encode(raw).decode(), hashlib.sha256(raw).hexdigest()


class BundleLoaderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="v3_loader_test_", dir=V3 / "dist")
        self.root = Path(self.temporary.name)
        self.addCleanup(self.temporary.cleanup)

    def test_nested_v2_mount_is_accepted_and_runtime_updated_without_cache_deletion(self):
        source = self.root / "input/datasets/owner/project"
        relative = fixture_bundle(source)
        cache = self.root / "working/workspace/shared_cache/keep.npy"
        cache.parent.mkdir(parents=True)
        cache.write_bytes(b"existing cache")
        overlay, digest = fixture_overlay()
        workspace, report = LOADER.prepare_kaggle_workspace(
            self.root / "input", self.root / "working", overlay, digest,
            [relative, "Graduation-Project/runtime.py", "Graduation-Project/legacy_prompt.txt"],
        )
        self.assertEqual(report["bundle_version"], "ablation_v3_kaggle_bundle_v2")
        self.assertEqual((workspace / relative).read_bytes(), b"frozen data\n")
        self.assertTrue((workspace / "Graduation-Project/legacy_prompt.txt").is_file())
        self.assertEqual(cache.read_bytes(), b"existing cache")

    def test_renamed_zip_is_detected_without_requiring_a_fixed_filename(self):
        source = self.root / "source"
        fixture_bundle(source)
        inputs = self.root / "input/datasets/owner/renamed"
        inputs.mkdir(parents=True)
        with zipfile.ZipFile(inputs / "my-upload.zip", "w") as archive:
            for path in source.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(source).as_posix())
        candidates, _ = LOADER.discover_kaggle_bundles(self.root / "input")
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["kind"], "zip")

    def test_directory_link_and_cycle_are_followed_safely(self):
        actual = self.root / "actual_bundle"
        fixture_bundle(actual)
        mount = self.root / "input/datasets/owner/project"
        mount.parent.mkdir(parents=True)
        loop = actual / "loop"
        if os.name == "nt":
            for link, target in ((mount, actual), (loop, actual)):
                result = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
                if result.returncode:
                    self.skipTest("Directory junctions unavailable")
        else:
            mount.symlink_to(actual, target_is_directory=True)
            loop.symlink_to(actual, target_is_directory=True)
        candidates, _ = LOADER.discover_kaggle_bundles(self.root / "input")
        self.assertEqual(len(candidates), 1)

    def test_corrupt_source_is_rejected_before_runtime_installation(self):
        source = self.root / "input/datasets/owner/project"
        relative = fixture_bundle(source)
        (source / "workspace" / relative).write_bytes(b"broken data\n")
        overlay, digest = fixture_overlay()
        with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
            LOADER.prepare_kaggle_workspace(self.root / "input", self.root / "working", overlay, digest, [relative])
        self.assertFalse((self.root / "working/workspace/Graduation-Project/runtime.py").exists())

    def test_empty_or_unsupported_input_reports_search_evidence(self):
        fixture_bundle(self.root / "input/datasets/owner/project", version=99)
        overlay, digest = fixture_overlay()
        with self.assertRaisesRegex(FileNotFoundError, "v99"):
            LOADER.prepare_kaggle_workspace(self.root / "input", self.root / "working", overlay, digest, [])

    def test_paths_cannot_escape_working_directory(self):
        for path in ("../secret", "/absolute", "C:/absolute", "..\\secret"):
            with self.assertRaises(ValueError):
                LOADER._bundle_relative_path(path)

    @unittest.skipUnless((V3 / "dist/ablation_v3_kaggle_bundle_v2.zip").is_file(), "Local v2 artifact unavailable")
    def test_actual_downloaded_notebooks_can_upgrade_the_real_v2_bundle(self):
        prefixes = []
        for path in V3.glob("*/semantic_models_*.ipynb"):
            nb = json.loads(path.read_text(encoding="utf-8"))
            code = next(cell for cell in nb["cells"] if cell.get("cell_type") == "code")
            source = "".join(code["source"])
            ast.parse(source)
            prefixes.append(source.split("# END EMBEDDED KAGGLE LOADER", 1)[0])
            self.assertIn('ABLATION_V3_RUN_INFERENCE", "0"', source)
            self.assertEqual(code.get("outputs"), [])
        self.assertEqual(len(prefixes), 4)
        self.assertTrue(all(prefix == prefixes[0] for prefix in prefixes))
        scope = {}
        exec(compile(prefixes[0], "embedded_notebook_loader", "exec"), scope)
        source = self.root / "input/datasets/owner/project"
        source.mkdir(parents=True)
        with zipfile.ZipFile(V3 / "dist/ablation_v3_kaggle_bundle_v2.zip") as archive:
            archive.extractall(source)
        workspace, report = scope["prepare_kaggle_workspace"](
            self.root / "input", self.root / "working", scope["RUNTIME_OVERLAY_B64"],
            scope["RUNTIME_OVERLAY_SHA256"], scope["REQUIRED_BUNDLE_FILES"],
        )
        self.assertEqual(report["bundle_version"], "ablation_v3_kaggle_bundle_v2")
        for dataset in ("Devign", "Reveal"):
            self.assertTrue((workspace / f"Graduation-Project/Ablation_V2/{dataset}/Contract/prompt_goc_v1_legacy.txt").is_file())
        runner = (workspace / "Graduation-Project/Ablation_V3/ablation_v3_runner.py").read_text(encoding="utf-8")
        self.assertIn('"retrieval_schema_version": base.RETRIEVAL_SCHEMA_VERSION', runner)
        self.assertIn("Missing preparation inputs", runner)


if __name__ == "__main__":
    unittest.main()
