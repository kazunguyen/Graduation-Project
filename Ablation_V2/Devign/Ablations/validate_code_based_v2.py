"""Local regression checks; optional real-cache checks never call Vertex/Joern."""
from __future__ import annotations

import argparse
import json
import itertools
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import code_based_runner as runner


def jaccard(a, b):
    return len(a & b) / len(a | b) if a | b else 0.0


class Controls(unittest.TestCase):
    def setUp(self):
        self.base = SimpleNamespace(jaccard=jaccard)
        self.ranked = [
            {"score": score, "demo": {"record_id": str(i), "sealed_label": label}, "features": {"tokens": set(tokens)}}
            for i, (score, label, tokens) in enumerate([(1.0, 1, "ab"), (0.95, 1, "ab"), (0.9, 1, "xy"), (0.8, 0, "cd"), (0.7, 0, "ef")])
        ]

    def test_native_demo_budget_and_mmr_dependency(self):
        baseline, _ = runner.select_demos(self.ranked, set(), self.base)
        mmr, _ = runner.select_demos(self.ranked, {"C8"}, self.base)
        self.assertEqual([r["demo"]["record_id"] for r in baseline], ["0"])
        self.assertEqual(baseline, mmr)
        balanced, fallback = runner.select_demos(self.ranked, {"C2"}, self.base)
        diverse, _ = runner.select_demos(self.ranked, {"C2", "C8"}, self.base)
        self.assertEqual([r["demo"]["record_id"] for r in balanced], ["0", "1", "3", "4"])
        self.assertEqual([r["demo"]["record_id"] for r in diverse], ["0", "2", "3", "4"])
        self.assertEqual(fallback, [])

    def test_class_shortfall_stays_in_semantic_shortlist(self):
        pool = [dict(r, demo=dict(r["demo"], sealed_label=1)) for r in self.ranked]
        chosen, fallback = runner.select_demos(pool, {"C2"}, self.base)
        self.assertEqual(len(chosen), 4)
        self.assertEqual(len({r["demo"]["record_id"] for r in chosen}), 4)
        self.assertEqual(len(fallback), 2)

    def test_fast_syntax_is_exact_native_weighted_distance(self):
        sequences = [list(tokens) for size in range(5) for tokens in itertools.product(("AST_A", "AST_B"), repeat=size)]
        for a in sequences:
            for b in sequences:
                self.assertEqual(runner.native_syntax_similarity(a, b), runner.rp.sequence_similarity(a, b, substitution_cost=2))

    def test_arm_controls_and_independent_raw_slice(self):
        for arm, (code, _) in runner._NO.items():
            self.assertEqual(set(runner.ARM_SPECS[arm]["enabled"]), runner.IMPROVEMENTS - {code})
        for arm, (code, _) in runner._PLUS.items():
            self.assertEqual(runner.ARM_SPECS[arm]["enabled"], [code])
        self.assertNotIn("C5", runner.ARM_SPECS["plus_c6"]["enabled"])

    def test_slice_reaches_dependencies_and_keeps_caps(self):
        graph = {"schema": "cached_pdg_v2", "nodes": [
            {"id": "unrelated", "type": "PDG_NODE", "code": "unused"},
            {"id": "sink", "type": "PDG_NODE", "code": "memcpy(dst, src, n)"},
            {"id": "input", "type": "PDG_NODE", "code": "src = input"}],
            "edges": [{"src": "input", "dst": "sink", "label": "DDG"}]}
        policy = {"graph_nodes_max": 2, "graph_edges_max": 1}
        sliced, meta = runner.slice_pdg(graph, policy)
        self.assertEqual({n["id"] for n in sliced["nodes"]}, {"sink", "input"})
        self.assertEqual(meta["slice_status"], "reverse_reachable_pdg")
        for render in (runner.rp.raw_graph_context, runner.verbalize):
            text, counts = render(sliced, policy)
            self.assertNotIn("unused", text)
            self.assertEqual((counts["nodes"], counts["edges"]), (2, 1))

    def test_empty_graph_retained_as_unavailable(self):
        graph = {"nodes": [], "edges": [], "schema": "cached_pdg_v2"}
        sliced, meta = runner.slice_pdg(graph, {"graph_nodes_max": 40})
        self.assertEqual(meta["slice_status"], "graph_unavailable")
        text, counts = runner.verbalize(sliced, {"graph_nodes_max": 40, "graph_edges_max": 80})
        self.assertIn("GRAPH UNAVAILABLE", text)
        self.assertEqual(counts["nodes"], 0)

    def test_missing_reveal_snapshot_does_not_encode(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = runner.AblationConfig(root=Path(folder), dataset="reveal")
            with self.assertRaisesRegex(RuntimeError, "will not re-encode or invoke Joern"):
                runner.CodeBasedPipeline(cfg, "full")

    def test_source_freeze_rejects_changed_input(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source"
            source.mkdir()
            artifact = root / "input.txt"
            artifact.write_text("original")
            config = {"dataset": "devign"}
            (source / "freeze.json").write_text(json.dumps({"config": config, "files": {"input.txt": runner.rp.file_hash(artifact)}}))
            pipeline = runner.CodeBasedPipeline.__new__(runner.CodeBasedPipeline)
            pipeline.root, pipeline.source_output = root, source
            pipeline.source_manifest = {"config": config, "contract_sha256": runner.rp.file_hash(artifact)}
            pipeline.contract_path = artifact
            pipeline._validate_source_freeze()
            artifact.write_text("changed")
            with self.assertRaisesRegex(ValueError, "Baseline frozen artifact changed"):
                pipeline._validate_source_freeze()

    def test_inference_rejects_prompt_drift_before_api_calls(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            prompt = root / "prompts.jsonl"
            prompt.write_text("original")
            pipeline = runner.CodeBasedPipeline.__new__(runner.CodeBasedPipeline)
            pipeline.root, pipeline.output, pipeline.cache = root, root / "output", root / "cache"
            pipeline.cfg = runner.rp.Config(root=root, dataset="devign", split="test")
            pipeline.output.mkdir()
            runner.rp.write_json(pipeline.output / "freeze.json", {"files": {"prompts.jsonl": runner.rp.file_hash(prompt)}, "config": {}})
            prompt.write_text("changed")
            with self.assertRaisesRegex(ValueError, "Frozen input changed"):
                pipeline.infer()

    def test_evaluation_rejects_stale_completion(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pipeline = runner.CodeBasedPipeline.__new__(runner.CodeBasedPipeline)
            pipeline.root, pipeline.output, pipeline.cache = root, root / "output", root / "cache"
            pipeline.cfg = runner.rp.Config(root=root, dataset="devign", split="test")
            runner.rp.write_json(pipeline.output / "freeze.json", {"files": {}})
            runner.rp.write_json(pipeline.output / "completion.json", {"freeze_sha256": "old"})
            with self.assertRaisesRegex(ValueError, "different preparation"):
                pipeline.evaluate()

    def test_ranking_checkpoint_recovers_partial_tail_and_rejects_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = runner.CodeBasedPipeline.__new__(runner.CodeBasedPipeline)
            pipeline.cache = Path(folder)
            pipeline.cfg = runner.rp.Config()
            pipeline.source_manifest = {"graph_feature_identity": "graph", "train_identity": "train"}
            path, _ = pipeline._ranking_checkpoint([])
            row = {"record_id": "target", "code_sha256": "code", "scores": []}
            row["row_sha256"] = runner.rp.fingerprint(row)
            path.write_bytes(json.dumps(row).encode() + b'\n{"record_id":')
            _, prior = pipeline._ranking_checkpoint([])
            self.assertEqual(list(prior), ["target"])
            with path.open("a") as handle:
                handle.write(json.dumps(row) + "\n")
            with self.assertRaisesRegex(ValueError, "duplicate mismatch"):
                pipeline._ranking_checkpoint([])

    def test_all_notebook_code_compiles_and_points_to_v3(self):
        ablation = Path(__file__).resolve().parents[2]
        count = 0
        for dataset in ("Devign", "Reveal"):
            for spec in runner.ARM_SPECS.values():
                for path in (ablation / dataset / "Ablations" / spec["folder"]).glob("*.ipynb"):
                    notebook = json.loads(path.read_text(encoding="utf-8"))
                    code = "\n".join("".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code")
                    compile(code, str(path), "exec")
                    self.assertIn("from code_based_runner import", code)
                    self.assertIn("test_v3", code)
                    count += 1
        self.assertEqual(count, 32)

    def test_colab_prepare_notebooks_use_isolated_v3_artifacts(self):
        ablation = Path(__file__).resolve().parents[2]
        for dataset in ("Devign", "Reveal"):
            path = ablation / dataset / "Ablations" / "Colab" / f"{dataset.lower()}_retrieval_colab.ipynb"
            notebook = json.loads(path.read_text(encoding="utf-8"))
            source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])
            self.assertIn("test_v3", source)
            self.assertIn("_v3", source)
            self.assertNotIn("test_v2", source)
            self.assertNotIn("_v2", source)
            for cell in notebook["cells"]:
                if cell["cell_type"] == "code":
                    code = "".join(line for line in cell["source"] if not line.startswith("%"))
                    compile(code, str(path), "exec")


def validate_real_cache(dataset):
    """Validate full cached cohort; replay representative baseline prompts exactly."""
    root = Path(__file__).resolve().parents[4]
    pipeline = runner.CodeBasedPipeline(runner.AblationConfig(root=root, dataset=dataset, run_inference=False), "grace_baseline")
    print("Validating canonical full cohort", flush=True)
    targets, train = pipeline.load_rows()
    print("Validating full CodeT5 vectors, projection and semantic top5", flush=True)
    candidates, semantic, by_id = pipeline._inputs(targets, train)
    pipeline.graph_index = {r["code_sha256"]: r for r in runner.rp.iter_jsonl(pipeline.source_output / "graph_feature_index.jsonl")}
    if runner.rp.fingerprint(sorted((h, g["feature_sha256"]) for h, g in pipeline.graph_index.items())) != pipeline.source_manifest["graph_feature_identity"]:
        raise AssertionError("Graph index fingerprint mismatch")
    prompts = runner.rp.read_jsonl(pipeline.source_output / "prompts" / "prompts.jsonl")
    retrievals = runner.rp.read_jsonl(pipeline.source_output / "retrieval" / "retrievals.jsonl")
    positions = set(range(0, len(targets), max(1, len(targets) // 20)))
    positions.add(max(range(len(targets)), key=lambda i: len(targets[i]["code"])))
    positions.update(i for i, t in enumerate(targets) if pipeline.graph_index[t["code_sha256"]]["nodes"] == 0)
    policy = pipeline.contract["prompt_context_policy"]["truncation_policy"] | {"context_limit": pipeline.contract["prompt_context_policy"]["context_limit"]}
    checked = 0
    for i in sorted(positions):
        target = targets[i]
        tg = pipeline._graph(target["code_sha256"])
        ranked = []
        for candidate in semantic[i]["semantic_candidates"]:
            demo = by_id[candidate["record_id"]]
            dg = pipeline._graph(demo["code_sha256"])
            lexical = runner.rp.jaccard_tokens(target["code"], demo["code"])
            syntax = runner.native_syntax_similarity(tg["ast_edge_tokens"], dg["ast_edge_tokens"]) if tg["ast_edge_tokens"] and dg["ast_edge_tokens"] else 0.0
            score = pipeline.cfg.lexical_weight * lexical + (1 - pipeline.cfg.lexical_weight) * syntax
            ranked.append({"score": score, "demo": demo, "features": pipeline.base.features(demo["code"])})
        selected, _ = runner.select_demos(ranked, set(), pipeline.base)
        demo = selected[0]["demo"]
        demos = [{"record_id": demo["record_id"], "code_sha256": demo["code_sha256"], "code": demo["code"], "label": int(demo["sealed_label"])}]
        if demos != retrievals[i]["selected_demos"]:
            raise AssertionError(f"Native selection differs: {target['record_id']}")
        text, counts = runner.rp.raw_graph_context(tg, policy)
        prompt, truncation = runner.rp.fit_contracted_prompt(pipeline.base, pipeline.template_path.read_text(encoding="utf-8"), target["code"], text, demos, runner.BASE_INSTRUCTION, policy)
        if runner.rp.digest(prompt) != prompts[i]["prompt_sha256"] or truncation != prompts[i]["prompt_truncation"] or counts != prompts[i]["graph_counts"]:
            raise AssertionError(f"Native prompt differs: {target['record_id']}")
        checked += 1
        if checked % 10 == 0:
            print(f"Baseline prompt replays matched: {checked}/{len(positions)}", flush=True)
    offsets = pipeline._pdg_offsets()
    pdg_checks = 0
    for i in sorted(positions)[:25]:
        pdg = pipeline._pdg(targets[i], offsets)
        sliced, meta = runner.slice_pdg(pdg, policy)
        for render in (runner.rp.raw_graph_context, runner.verbalize):
            _, counts = render(sliced, policy)
            if counts["nodes"] > policy["graph_nodes_max"] or counts["edges"] > policy["graph_edges_max"]:
                raise AssertionError("C6 graph cap exceeded")
        pdg_checks += 1
    print(json.dumps({"dataset": dataset, "full_train_vectors_verified": len(train), "full_target_vectors_verified": len(targets), "common_top50_and_semantic_top5_verified": len(candidates), "baseline_prompt_replays_matched": checked, "pdg_slice_checks": pdg_checks, "vertex_calls": 0, "joern_calls": 0, "encoder_calls": 0}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--real-cache", choices=["devign", "reveal"])
    parser.add_argument("--prepare-arm", choices=list(runner.ARM_SPECS), action="append", default=[])
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Controls))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.real_cache:
        validate_real_cache(args.real_cache)
    for arm in args.prepare_arm:
        cfg = runner.AblationConfig(root=Path(__file__).resolve().parents[4], dataset=args.real_cache or "devign", run_inference=False)
        manifest = runner.run_stage(cfg, arm, "prepare")
        print(json.dumps({"prepared_arm": arm, "target_count": manifest["target_count"], "baseline_prompt_equivalence_checked": manifest["baseline_prompt_equivalence_checked"], "prompt_graph_unavailable_count": manifest["prompt_graph_unavailable_count"], "slice_status_counts": manifest["slice_status_counts"], "vertex_calls": 0}, indent=2), flush=True)
