"""Code-based ablations; heavy inputs are read from verified reproduction caches.

Legacy test/ and test_v2/ artifacts are historical. New runs write test_v3/
and only small derived caches under Ablations/_v3/. This module never encodes or runs Joern.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from collections import Counter, deque
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

REPRO_DIR = Path(__file__).resolve().parents[2] / "Reproduced-Code-Based"
if str(REPRO_DIR) not in sys.path:
    sys.path.insert(0, str(REPRO_DIR))
_name = "ablation_v2_reproduction_engine"
if _name not in sys.modules:
    _spec = importlib.util.spec_from_file_location(_name, REPRO_DIR / "reproduction_pipeline.py")
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[_name] = _module
    _spec.loader.exec_module(_module)
rp = sys.modules[_name]

IMPROVEMENTS = frozenset({"C1", "C2", "C3", "C5", "C6", "C7", "C8"})
_NO = {
    "no_c1_hybrid_retrieval": ("C1", "No-C1-hybrid-retrieval"),
    "no_c2_stratified_demo_selection": ("C2", "No-C2-stratified-demo-selection"),
    "no_c3_gepa_prompt_optimization": ("C3", "No-C3-GEPA-prompt-optimization"),
    "no_c5_graph_verbalization": ("C5", "No-C5-graph-verbalization"),
    "no_c6_graph_slicing": ("C6", "No-C6-graph-slicing"),
    "no_c7_security_cot": ("C7", "No-C7-security-cot"),
    "no_c8_mmr_demo_selection": ("C8", "No-C8-mmr-demo-selection"),
}
_PLUS = {
    "plus_c1": ("C1", "Plus-C1-tri-signal-retrieval"),
    "plus_c2": ("C2", "Plus-C2-stratified-demos"),
    "plus_c3": ("C3", "Plus-C3-gepa-prompt"),
    "plus_c5": ("C5", "Plus-C5-graph-verbalization"),
    "plus_c6": ("C6", "Plus-C6-graph-slicing"),
    "plus_c7": ("C7", "Plus-C7-security-cot"),
    "plus_c8": ("C8", "Plus-C8-mmr-selection"),
}
ARM_SPECS = {
    "grace_baseline": {"folder": "Grace-baseline", "enabled": []},
    "full": {"folder": "Full-cai-tien", "enabled": sorted(IMPROVEMENTS)},
    **{arm: {"folder": folder, "enabled": sorted(IMPROVEMENTS - {code}), "disabled": code}
       for arm, (code, folder) in _NO.items()},
    **{arm: {"folder": folder, "enabled": [code], "addition": [code]}
       for arm, (code, folder) in _PLUS.items()},
}
BASE_INSTRUCTION = (
    "You are now an excellent programmer. You are conducting a function vulnerability detection task for C/C++ language. "
    "Determine whether the target function contains a software vulnerability. Use the target code, graph context, and labeled reference example as evidence."
)
SINK = re.compile(r"\b(?:memcpy|memmove|strcpy|strcat|sprintf|snprintf|gets|scanf|free|realloc|system|exec\w*|read|recv|write|send)\s*\(", re.I)


def native_syntax_similarity(a, b):
    """Exact native edit similarity with insertion/deletion 1, substitution 2.

    This distance is len(a)+len(b)-2*LCS. Bitset LCS avoids the quadratic
    Python fallback when RapidFuzz is absent; the scores are identical.
    """
    total = len(a) + len(b)
    if not total:
        return 1.0
    if len(a) > len(b):
        a, b = b, a
    masks = {}
    for i, token in enumerate(a):
        masks[token] = masks.get(token, 0) | (1 << i)
    state = 0
    for token in b:
        x = state | masks.get(token, 0)
        state = x & ~(x - ((state << 1) | 1))
    return (2 * state.bit_count()) / total


@dataclass(frozen=True)
class AblationConfig:
    root: Path
    dataset: str = "devign"
    split: str = "test"
    workers: int = 4
    inference_workers: int = 10
    run_inference: bool = True
    max_targets: int | None = None


def select_demos(ranked, enabled, base):
    """Keep native one-demo budget unless the C2 multi-demo change is enabled.

Class shortfalls are filled strictly within semantic top-5. C8 alone has no
diversity effect with one demo; this is recorded rather than changing a control.
"""
    remaining = sorted(ranked, key=lambda r: (-r["score"], r["demo"]["record_id"]))
    desired = 4 if "C2" in enabled else 1
    if len(remaining) < desired:
        raise ValueError("Semantic shortlist is too small for the demo budget")
    selected = []
    quotas = [1, 1, 0, 0] if "C2" in enabled else [None]
    fallback = []
    for label in quotas:
        pool = [r for r in remaining if label is None or int(r["demo"]["sealed_label"]) == label]
        if not pool:
            fallback.append({"reason": "semantic_top5_lacks_class", "label": label})
            pool = remaining
        if "C8" in enabled and selected:
            def mmr(item):
                previous = [r for r in selected if label is None or int(r["demo"]["sealed_label"]) == label]
                diversity = max((base.jaccard(item["features"]["tokens"], r["features"]["tokens"]) for r in previous), default=0.0)
                return 0.6 * item["score"] - 0.4 * diversity
            best = min(pool, key=lambda r: (-mmr(r), r["demo"]["record_id"]))
        else:
            best = min(pool, key=lambda r: (-r["score"], r["demo"]["record_id"]))
        selected.append(best)
        remaining.remove(best)
    return selected, fallback


def slice_pdg(graph, policy):
    """Heuristic reverse reachability on the existing PDG, capped after traversal."""
    nodes = graph["nodes"]
    ids = {n["id"] for n in nodes}
    sinks = [n["id"] for n in nodes if SINK.search(n.get("code", ""))]
    if not nodes or not graph["edges"]:
        return graph, {"slice_status": "graph_unavailable", "sink_count": 0}
    if not sinks:
        return graph, {"slice_status": "no_sink_whole_prefix", "sink_count": 0}
    parents = {}
    for e in graph["edges"]:
        if e["src"] in ids and e["dst"] in ids:
            parents.setdefault(e["dst"], []).append(e["src"])
    queue = deque(sorted(sinks))
    reached = set(queue)
    order = []
    while queue:
        nid = queue.popleft()
        order.append(nid)
        for parent in sorted(parents.get(nid, [])):
            if parent not in reached:
                reached.add(parent)
                queue.append(parent)
    kept = set(order[:int(policy["graph_nodes_max"])])
    by_id = {n["id"]: n for n in nodes}
    sliced = dict(graph, nodes=[by_id[nid] for nid in order if nid in kept],
                  edges=[e for e in graph["edges"] if e["src"] in kept and e["dst"] in kept])
    return sliced, {"slice_status": "reverse_reachable_pdg", "sink_count": len(sinks), "reachable_node_count": len(reached)}


def verbalize(graph, policy):
    """Change representation of the same capped graph; preserve legacy limitations."""
    raw, counts = rp.raw_graph_context(graph, policy)
    if counts["nodes"] == 0 or counts.get("legacy_cache"):
        # The legacy prefix cannot support invented endpoint ownership.
        if counts["nodes"] == 0:
            return raw, counts
        header = "JOERN AST TYPES AND ORIGINAL EDGES (node-to-edge mapping unavailable):\n"
        nodes = graph["nodes"][:int(policy["graph_nodes_max"])]
        edges = graph["edges"][:int(policy["graph_edges_max"])]
    else:
        header = "JOERN GRAPH VERBALIZATION:\n"
        nodes = graph["nodes"][:int(policy["graph_nodes_max"])]
        chosen = {n["id"] for n in nodes}
        edges = [e for e in graph["edges"] if e["src"] in chosen and e["dst"] in chosen][:int(policy["graph_edges_max"])]
    if counts.get("legacy_cache"):
        lines = [f"AST item {i + 1} has type {n['type']} and code {n.get('code', '')}." for i, n in enumerate(nodes)]
        lines += [f"Original Joern edge: {e['src']} connects to {e['dst']} through {e['label']}." for e in edges]
    else:
        lines = [f"Node {n['id']} has type {n['type']} and code {n.get('code', '')}." for n in nodes]
        lines += [f"Node {e['src']} connects to node {e['dst']} through {e['label']}." for e in edges]
    return header + "\n".join(lines), counts


class CodeBasedPipeline(rp.Pipeline):
    def __init__(self, config, arm):
        if arm not in ARM_SPECS:
            raise ValueError(f"Unknown arm: {arm}")
        if config.dataset not in {"devign", "reveal"} or config.split != "test" or config.max_targets is not None:
            raise ValueError("Code-based v2 arms use the complete frozen Devign/ReVeal test cohort")
        root = Path(config.root).resolve()
        source = root / "Graduation-Project" / "Ablation_V2" / "Reproduced-Code-Based" / config.dataset / f"{config.split}_v3"
        manifest_path = source / "run_manifest.json"
        if not manifest_path.is_file() or not (source / "freeze.json").is_file():
            raise RuntimeError(f"Code-based {config.dataset} preparation/freeze is not ready. Let its full-pipeline.ipynb finish, then rerun. Existing caches are kept; this runner will not re-encode or invoke Joern.")
        self.source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        source_cfg = self.source_manifest["config"]
        if self.source_manifest.get("profile") != "code" or source_cfg["dataset"] != config.dataset or source_cfg["split"] != config.split:
            raise ValueError("Source is not the requested code-based test preparation")
        if source_cfg.get("max_targets") is not None or source_cfg.get("joern_shard_count", 1) != 1:
            raise ValueError("Source preparation is a subset or a Joern shard")
        # Keep native retrieval/encoder parameters exactly as frozen in baseline.
        params = {key: value for key, value in source_cfg.items() if key in rp.Config.__dataclass_fields__}
        params.update(root=root, workers=config.workers, inference_workers=config.inference_workers)
        if params.get("model_dir"):
            params["model_dir"] = str(rp.local_path(params["model_dir"], root))
        super().__init__(rp.Config(**params))
        self.arm = arm
        self.enabled = frozenset(ARM_SPECS[arm]["enabled"])
        self.source_output = source
        self.source_cache = self.cache
        self.lock_cache = self.source_cache
        self.cache = self.ablation / config.dataset.capitalize() / "Ablations" / "_v3"
        self.output = self.cache.parent / ARM_SPECS[arm]["folder"] / "test_v3"
        self.derived_config = config
        self._validate_source_freeze()

    def _validate_source_freeze(self):
        frozen = json.loads((self.source_output / "freeze.json").read_text(encoding="utf-8"))
        if frozen["config"] != self.source_manifest["config"]:
            raise ValueError("Baseline manifest/config differs from its freeze")
        for relative, expected in frozen["files"].items():
            if rp.file_hash(self.root / relative) != expected:
                raise ValueError(f"Baseline frozen artifact changed: {relative}")
        if self.source_manifest["contract_sha256"] != rp.file_hash(self.contract_path):
            raise ValueError("Baseline and ablation contract differ")

    def load_rows(self):
        # The generic adapter reads every parquet column, including large
        # unused graph columns in Devign. Project only the exact fields used by
        # that same adapter; its order, IDs, labels and hashes stay unchanged.
        import pyarrow.parquet as pq
        import yaml
        adapter = yaml.safe_load((self.manifest_path.parent / "canonical_schema.yaml").read_text(encoding="utf-8"))["adapters"][self.cfg.dataset]
        columns = list(dict.fromkeys(adapter[k] for k in ("code", "label", "source_id", "project", "commit_id") if adapter.get(k)))
        original = self.canonical.parquet_rows
        def bounded_rows(path, batch_size=64):
            parquet = pq.ParquetFile(path)
            for batch in parquet.iter_batches(batch_size=min(batch_size, 64), columns=columns, use_threads=False):
                yield from batch.to_pylist()
        try:
            self.canonical.parquet_rows = bounded_rows
            return super().load_rows()
        finally:
            self.canonical.parquet_rows = original

    def _inputs(self, targets, train):
        import numpy as np
        m = self.source_manifest
        if m["target_identity"] != rp.identity(targets) or m["train_identity"] != rp.identity(train):
            raise ValueError("Baseline ordered ID/code identities differ")
        for role, rows in (("train", train), ("targets", targets)):
            expected = m["vector_manifest"][role]
            spec = expected["spec"]
            if spec["rows"] != rp.identity(rows) or spec["pooling"] != "cls" or spec["architecture"] != "T5Encoder":
                raise ValueError("CodeT5 identity/architecture/pooling mismatch")
            cache_path = self.source_cache / "codet5" / (rp.fingerprint(spec) + ".npy")
            meta = json.loads(cache_path.with_suffix(".json").read_text(encoding="utf-8"))
            if meta != expected or rp.file_hash(cache_path) != expected["sha256"]:
                raise ValueError("CodeT5 cache bytes or manifest changed")
            vectors = np.load(cache_path, allow_pickle=False, mmap_mode="r")
            if list(vectors.shape) != expected["shape"] or vectors.shape != (len(rows), 768) or not np.isfinite(vectors).all():
                raise ValueError("CodeT5 vector shape/non-finite mismatch")
            row_index = rp.read_jsonl(cache_path.with_suffix(".index.jsonl"))
            if row_index != [{"record_id": r["record_id"], "code_sha256": r["code_sha256"]} for r in rows]:
                raise ValueError("CodeT5 per-vector ID/code index mismatch")
            del vectors, row_index
        candidates = rp.read_jsonl(self.source_output / "retrieval" / "common_candidates.jsonl")
        semantic = rp.read_jsonl(self.source_output / "retrieval" / "semantic_candidates.jsonl")
        train_by_id = {r["record_id"]: r for r in train}
        if len(candidates) != len(targets) or len(semantic) != len(targets):
            raise ValueError("Candidate/semantic cohort count mismatch")
        for target, c, s in zip(targets, candidates, semantic):
            ids = c["initial_candidate_ids"]
            if c["record_id"] != target["record_id"] or c["code_sha256"] != target["code_sha256"] or len(ids) != 50 or len(set(ids)) != 50:
                raise ValueError("Common top-50 identity mismatch")
            if c["candidate_code_sha256"] != [train_by_id[rid]["code_sha256"] for rid in ids] or target["code_sha256"] in c["candidate_code_sha256"]:
                raise ValueError("Common top-50 code identity mismatch/leak")
            if any(s.get(k) != value for k, value in c.items()):
                raise ValueError("Semantic candidates have a different common pool")
            shortlist = s["semantic_candidates"]
            if len(shortlist) != self.cfg.semantic_top_k or len({r["record_id"] for r in shortlist}) != len(shortlist) or any(r["record_id"] not in ids or not np.isfinite(r["semantic_score"]) for r in shortlist):
                raise ValueError("Invalid semantic shortlist")
        if rp.fingerprint([(r["record_id"], r["initial_candidate_ids"]) for r in candidates]) != m["candidate_identity"]:
            raise ValueError("Common candidate fingerprint changed")
        # semantic_candidates.jsonl is not part of the old freeze. Verify scores
        # against its checksummed whitening projection before trusting its order.
        vector_hash = __import__("hashlib").sha256()
        for role in ("train", "targets"):
            spec = m["vector_manifest"][role]["spec"]
            arr = np.load(self.source_cache / "codet5" / (rp.fingerprint(spec) + ".npy"), allow_pickle=False, mmap_mode="r")
            for start in range(0, len(arr), 128):
                vector_hash.update(arr[start:start + 128].tobytes())
        projection_spec = {"variant": "code", "vectors_sha256": vector_hash.hexdigest(), "train_count": len(train), "whitening_dim": self.cfg.whitening_dim, "tsne_dim": self.cfg.tsne_dim, "tsne_perplexity": self.cfg.tsne_perplexity, "tsne_iterations": self.cfg.tsne_iterations, "seed": 42}
        projection = self.source_cache / "projections" / (rp.fingerprint(projection_spec) + ".npy")
        pmeta = json.loads(projection.with_suffix(".json").read_text(encoding="utf-8"))
        if pmeta["spec"] != projection_spec or pmeta["sha256"] != rp.file_hash(projection):
            raise ValueError("Whitening projection identity changed")
        projected = np.load(projection, allow_pickle=False, mmap_mode="r")
        lookup = {r["record_id"]: i for i, r in enumerate(train)}
        for j, (c, s) in enumerate(zip(candidates, semantic)):
            ids = c["initial_candidate_ids"]
            scores = projected[[lookup[rid] for rid in ids]] @ projected[len(train) + j]
            ranked = sorted(zip(ids, scores.tolist()), key=lambda x: (-x[1], x[0]))[:self.cfg.semantic_top_k]
            if [rid for rid, _ in ranked] != [r["record_id"] for r in s["semantic_candidates"]] or not np.allclose([score for _, score in ranked], [r["semantic_score"] for r in s["semantic_candidates"]], rtol=1e-10, atol=1e-12):
                raise ValueError("Semantic order/scores differ from native whitening/IP")
        return candidates, semantic, train_by_id

    @lru_cache(maxsize=2)
    def _graph(self, code_hash):
        card = self.source_cache / "joern" / code_hash
        path = card / "features.json.gz"
        if not path.is_file():
            path = card / "features.json"
        graph = rp.read_graph_feature(path)
        checksum = graph.pop("feature_sha256", None)
        if graph.get("code_sha256") != code_hash or checksum != rp.fingerprint(graph) or self.graph_index.get(code_hash, {}).get("feature_sha256") != checksum:
            raise ValueError("Joern feature hash/identity mismatch")
        if graph.get("schema") == "joern_legacy_text_v1":
            if not graph.get("legacy_provenance", {}).get("source_cache_sha256"):
                raise ValueError("Legacy Joern provenance is missing")
        elif graph.get("schema") == "joern_whole_graph_v3":
            if rp.file_hash(rp.local_path(graph["source_cpg"], self.root)) != graph["source_cpg_sha256"]:
                raise ValueError("Joern CPG bytes changed")
        else:
            raise ValueError("Unsupported Joern cache schema")
        return graph | {"feature_sha256": checksum}

    def _pdg_offsets(self):
        source = self.paths["cpg"]
        source_hash = rp.file_hash(source)
        path = self.cache / ("pdg_offsets_" + source_hash + ".json")
        if path.is_file():
            offsets = json.loads(path.read_text(encoding="utf-8"))
        else:
            offsets = {}
            with source.open("rb") as handle:
                while True:
                    offset = handle.tell()
                    line = handle.readline()
                    if not line:
                        break
                    if line.strip():
                        row = json.loads(line)
                        if row["record_id"] in offsets:
                            raise ValueError("Duplicate PDG record ID")
                        offsets[row["record_id"]] = [offset, len(line)]
            rp.write_json(path, offsets)
        self.pdg_source_hash = source_hash
        return offsets

    def _pdg(self, target, offsets):
        offset, size = offsets[target["record_id"]]
        with self.paths["cpg"].open("rb") as handle:
            handle.seek(offset)
            row = json.loads(handle.read(size))
        if row["record_id"] != target["record_id"] or row["code_sha256"] != target["code_sha256"]:
            raise ValueError("C6 PDG ID/code hash mismatch")
        labels = row.get("node_labels", {})
        edges = row.get("edge_records")
        if edges is None:
            edges = []
            for e in row.get("edges", []):
                if isinstance(e, dict):
                    edges.append(e)
                else:
                    match = re.fullmatch(r"\s*(\S+)\s*->\s*(\S+?)(?:\s*\[(.*?)\])?\s*", e)
                    if match is None:
                        raise ValueError("Unsupported cached PDG edge")
                    edges.append({"src": match[1], "dst": match[2], "label": match[3] or ""})
        edges = [{"src": str(e["src"]), "dst": str(e["dst"]), "label": str(e.get("label", ""))} for e in edges]
        # No fabricated mapping. Empty exports remain explicitly unavailable.
        if row.get("node_count", 0) and not labels:
            raise ValueError("C6 requires real node_labels in the existing PDG")
        return {"schema": "cached_pdg_v2", "nodes": [{"id": str(nid), "type": "PDG_NODE", "code": str(label)} for nid, label in sorted(labels.items())], "edges": edges}

    def _ranking_checkpoint(self, semantic):
        key = rp.fingerprint({"schema": "native_top5_ranking_v2", "semantic": rp.fingerprint(semantic), "graph": self.source_manifest["graph_feature_identity"], "train": self.source_manifest["train_identity"], "lexical_weight": self.cfg.lexical_weight, "native_engine": rp.file_hash(Path(rp.__file__)), "runner": rp.file_hash(Path(__file__))})
        checkpoint = self.cache / "rankings" / (key + ".jsonl")
        prior = {}
        for row in rp.read_response_checkpoint(checkpoint):
            expected = row.pop("row_sha256", None)
            if expected != rp.fingerprint(row) or row["record_id"] in prior:
                raise ValueError("Native ranking checkpoint fingerprint/duplicate mismatch")
            prior[row["record_id"]] = row
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        return checkpoint, prior

    @rp.exclusive_stage
    def prepare(self):
        print(f"{self.arm}: verifying frozen baseline, canonical cohort and existing caches", flush=True)
        self._validate_source_freeze()
        targets, train = self.load_rows()
        candidates, semantic, train_by_id = self._inputs(targets, train)
        self.graph_index = {r["code_sha256"]: r for r in rp.iter_jsonl(self.source_output / "graph_feature_index.jsonl")}
        graph_identity = rp.fingerprint(sorted((h, g["feature_sha256"]) for h, g in self.graph_index.items()))
        if graph_identity != self.source_manifest["graph_feature_identity"]:
            raise ValueError("Baseline Joern feature index changed")
        policy = self.contract["prompt_context_policy"]["truncation_policy"] | {"context_limit": self.contract["prompt_context_policy"]["context_limit"]}
        instruction = BASE_INSTRUCTION
        instruction_source = "code_based_baseline"
        if "C3" in self.enabled:
            gepa = json.loads(self.paths["gepa_manifest"].read_text(encoding="utf-8"))
            if gepa.get("test_used_for_optimization") is not False or gepa.get("optimized_instruction_sha256") != rp.file_hash(self.paths["gepa_instruction"]):
                raise ValueError("Frozen GEPA instruction provenance mismatch")
            instruction = self.paths["gepa_instruction"].read_text(encoding="utf-8").strip()
            instruction_source = "frozen_gepa_instruction"
        if "C7" in self.enabled:
            instruction = self.base.SECURITY_COT + "\n\n" + instruction
        offsets = self._pdg_offsets() if "C6" in self.enabled else None
        schema_counts, slice_counts = Counter(), Counter()
        retrievals, prompts = [], []
        feature_by_id = {}
        ranking_path, prior_rankings = self._ranking_checkpoint(semantic)
        for number, (target, short) in enumerate(zip(targets, semantic), 1):
            tg = self._graph(target["code_sha256"])
            schema_counts[tg["schema"]] += 1
            tf = self.base.features(target["code"])
            ranking = []
            cached = prior_rankings.get(target["record_id"])
            if cached and (cached["code_sha256"] != target["code_sha256"] or [r["record_id"] for r in cached["scores"]] != [r["record_id"] for r in short["semantic_candidates"]]):
                raise ValueError("Ranking checkpoint target/candidate identity mismatch")
            saved = {r["record_id"]: r for r in cached["scores"]} if cached else {}
            for c in short["semantic_candidates"]:
                demo = train_by_id[c["record_id"]]
                df = feature_by_id.get(demo["record_id"])
                if df is None:
                    df = self.base.features(demo["code"])
                    feature_by_id[demo["record_id"]] = df
                dg = self._graph(demo["code_sha256"])
                if saved:
                    old = saved[demo["record_id"]]
                    lexical, syntax, native, signals = old["lexical"], old["syntax"], old["native_score"], old["signals"]
                else:
                    lexical = rp.jaccard_tokens(target["code"], demo["code"])
                    syntax = native_syntax_similarity(tg["ast_edge_tokens"], dg["ast_edge_tokens"]) if tg["ast_edge_tokens"] and dg["ast_edge_tokens"] else 0.0
                    native = self.cfg.lexical_weight * lexical + (1 - self.cfg.lexical_weight) * syntax
                    signals = {name: self.base.jaccard(tf[key], df[key]) for name, key in (("code", "tokens"), ("call", "calls"), ("guard", "guards"))}
                score = 0.55 * signals["code"] + 0.30 * signals["call"] + 0.15 * signals["guard"] if "C1" in self.enabled else native
                ranking.append({"score": score, "demo": demo, "features": df, "native_score": native, "lexical": lexical, "syntax": syntax, "signals": signals})
            if not saved:
                record = {"record_id": target["record_id"], "code_sha256": target["code_sha256"], "scores": [{k: v for k, v in r.items() if k not in {"demo", "features", "score"}} | {"record_id": r["demo"]["record_id"]} for r in ranking]}
                record["row_sha256"] = rp.fingerprint(record)
                with ranking_path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(json.dumps(record, sort_keys=True) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
            chosen, fallback = select_demos(ranking, self.enabled, self.base)
            demos = [{"record_id": r["demo"]["record_id"], "code_sha256": r["demo"]["code_sha256"], "code": r["demo"]["code"], "label": int(r["demo"]["sealed_label"])} for r in chosen]
            retrievals.append({**short, "selected_demos": demos, "mixed_score": chosen[0]["native_score"], "lexical_score": chosen[0]["lexical"], "syntactic_score": chosen[0]["syntax"], "retrieval_fallback": fallback, "ranking": [{k: v for k, v in r.items() if k not in {"demo", "features"}} | {"record_id": r["demo"]["record_id"]} for r in ranking]})
            prompt_graph = tg
            slice_meta = {}
            if offsets is not None:
                prompt_graph, slice_meta = slice_pdg(self._pdg(target, offsets), policy)
                slice_counts[slice_meta["slice_status"]] += 1
            graph_context, graph_meta = verbalize(prompt_graph, policy) if "C5" in self.enabled else rp.raw_graph_context(prompt_graph, policy)
            prompt, truncation = rp.fit_contracted_prompt(self.base, self.template_path.read_text(encoding="utf-8"), target["code"], graph_context, demos, instruction, policy)
            prompts.append({"record_id": target["record_id"], "code_sha256": target["code_sha256"], "dataset": self.cfg.dataset, "split": self.cfg.split, "prompt": prompt, "prompt_sha256": rp.digest(prompt), "selected_demo_ids": [d["record_id"] for d in demos], "selected_demo_code_sha256": [d["code_sha256"] for d in demos], "graph_view": ("cached_pdg_slice" if offsets is not None else "baseline_graph") + ("_verbalized" if "C5" in self.enabled else "_raw"), "graph_counts": graph_meta, "graph_source": str(self.paths["cpg"]) if offsets is not None else "baseline_joern_cache", "slice": slice_meta, "instruction_source": instruction_source, "enabled_improvements": sorted(self.enabled), "prompt_truncation": truncation})
            if number % 100 == 0 or number == len(targets):
                print(f"{self.arm}: prepared {number}/{len(targets)} using existing CodeT5/Joern caches", flush=True)
        # Baseline equivalence is a required check against the actual saved run.
        baseline = rp.read_jsonl(self.source_output / "prompts" / "prompts.jsonl")
        native = rp.read_jsonl(self.source_output / "retrieval" / "retrievals.jsonl")
        if not self.enabled:
            if [p["prompt_sha256"] for p in prompts] != [p["prompt_sha256"] for p in baseline] or [r["selected_demos"] for r in retrievals] != [r["selected_demos"] for r in native]:
                raise ValueError("Zero-improvement baseline differs from saved code-based prompts/demos")
        self._validate_source_freeze()
        if offsets is not None and rp.file_hash(self.paths["cpg"]) != self.pdg_source_hash:
            raise ValueError("C6 PDG changed during preparation")
        rp.write_jsonl(self.output / "retrieval" / "common_candidates.jsonl", candidates)
        rp.write_jsonl(self.output / "retrieval" / "semantic_candidates.jsonl", semantic)
        rp.write_jsonl(self.output / "retrieval" / "retrievals.jsonl", retrievals)
        rp.write_jsonl(self.output / "prompts" / "prompts.jsonl", prompts)
        self._graph.cache_clear()
        manifest = {"schema": "code_based_ablation_v2", "status": "prepared_before_inference", "profile": "code", "arm": self.arm, "dataset": self.cfg.dataset, "split": self.cfg.split, "target_count": len(targets), "enabled_improvements": sorted(self.enabled), "disabled_improvements": sorted(IMPROVEMENTS - self.enabled), "C4": "shared evaluator, always enabled", "config": asdict(self.cfg) | {"root": str(self.root)}, "source_run_manifest": str(self.source_output / "run_manifest.json"), "source_run_manifest_sha256": rp.file_hash(self.source_output / "run_manifest.json"), "contract_sha256": rp.file_hash(self.contract_path), "vector_manifest": self.source_manifest["vector_manifest"], "candidate_identity": self.source_manifest["candidate_identity"], "target_identity": self.source_manifest["target_identity"], "train_identity": self.source_manifest["train_identity"], "graph_feature_identity": graph_identity, "graph_schema_counts": dict(schema_counts), "slice_status_counts": dict(slice_counts), "cache_policy": "read heavy baseline caches in place; new derived artifacts only in _v3/test_v3", "native_stages": ["CodeT5 CLS", "train-only whitening/IP", "common top50", "semantic top5", "native lexical/syntactic reranking unless C1", "single demo unless C2", "raw graph unless C5/C6", "baseline instruction unless C3/C7", "shared model/context/parser/evaluator"], "C6_graph_source_adaptation": "User-selected existing PDG with verified target ID/code; differs from legacy AST/edge prefix in baseline; this contrast includes graph-source adaptation" if offsets is not None else None, "pdg_sha256": getattr(self, "pdg_source_hash", None), "C2_policy": "2 per class when available inside semantic top5; fill shortfall from same shortlist; four demos", "C8_policy": "MMR 0.6 relevance - 0.4 token diversity; no diversity effect when C2 is disabled and demo budget is one", "baseline_prompt_equivalence_checked": not self.enabled, "runner_sha256": rp.file_hash(Path(__file__))}
        manifest["baseline_graph_coverage"] = self.source_manifest["graph_coverage"]
        manifest["prompt_graph_available_count"] = sum(bool(p["graph_counts"]["nodes"] and p["graph_counts"]["source_edges"]) for p in prompts)
        manifest["prompt_graph_unavailable_count"] = len(targets) - manifest["prompt_graph_available_count"]
        rp.write_json(self.output / "run_manifest.json", manifest)
        return manifest

    @rp.exclusive_stage
    def freeze(self):
        # Repreparing a changed arm must invalidate old inference before reuse.
        manifest = json.loads((self.output / "run_manifest.json").read_text(encoding="utf-8"))
        if manifest["arm"] != self.arm or manifest["enabled_improvements"] != sorted(self.enabled):
            raise ValueError("Prepared arm controls differ from requested freeze")
        frozen = super().freeze()
        extra = [Path(__file__), self.source_output / "run_manifest.json", self.source_output / "freeze.json"]
        if "C3" in self.enabled:
            extra += [self.paths["gepa_instruction"], self.paths["gepa_manifest"]]
        if "C6" in self.enabled:
            extra += [self.paths["cpg"]]
        frozen["files"].update({str(p.relative_to(self.root)): rp.file_hash(p) for p in extra})
        rp.write_json(self.output / "freeze.json", frozen)
        return frozen

    @rp.exclusive_stage
    def evaluate(self):
        frozen = json.loads((self.output / "freeze.json").read_text(encoding="utf-8"))
        for relative, expected in frozen["files"].items():
            if rp.file_hash(self.root / relative) != expected:
                raise ValueError(f"Frozen ablation input changed: {relative}")
        completion = json.loads((self.output / "completion.json").read_text(encoding="utf-8"))
        if completion.get("freeze_sha256") != rp.file_hash(self.output / "freeze.json"):
            raise ValueError("Inference completion belongs to a different preparation")
        metrics = self.base.evaluate(self.output / "inference" / "raw_responses.jsonl", self.paths["labels"], self.output / "evaluation")
        manifest = json.loads((self.output / "run_manifest.json").read_text(encoding="utf-8"))
        manifest.update(status="complete", evaluation=metrics)
        # Preserve run_manifest.json frozen bytes; completion is separate.
        rp.write_json(self.output / "ablation_manifest.json", manifest)
        return manifest


def run_stage(config, arm, stage):
    pipeline = CodeBasedPipeline(config, arm)
    if stage == "prepare":
        manifest = pipeline.prepare()
        pipeline.freeze()
        return manifest
    if stage == "inference":
        return pipeline.infer()
    if stage == "evaluate":
        return pipeline.evaluate()
    raise ValueError(f"Unknown stage: {stage}")


def run_arm(config, arm):
    prepared = run_stage(config, arm, "prepare")
    if config.run_inference:
        run_stage(config, arm, "inference")
        return run_stage(config, arm, "evaluate")
    return prepared
