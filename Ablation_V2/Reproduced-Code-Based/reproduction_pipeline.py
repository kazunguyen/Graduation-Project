"""GRACE code/paper reconstructions under the shared evaluation contract.

No GEPA, balanced demos, security CoT, GraphVerb, sink slice or MMR. Contract
adaptations and underspecified author artifacts are recorded, never hidden.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import threading
from dataclasses import asdict, dataclass
from functools import wraps
import gc
from pathlib import Path
from typing import Any

from fpt_provider import load_fpt_settings, fpt_identity, fpt_sdk

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCHEMA = "grace_reproduction_v1"


def digest(value: bytes | str) -> str:
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    # Reuse a bounded buffer, including when hashing thousands of small files.
    buffer = bytearray(64 * 1024)
    view = memoryview(buffer)
    with path.open("rb", buffering=0) as f:
        while count := f.readinto(buffer):
            h.update(view[:count])
    return h.hexdigest()


def original_source_dir(root: Path) -> Path | None:
    """Find the original GRACE checkout, including its relocated D: workspace."""
    configured = os.environ.get("GRACE_ORIGINAL_CODE_DIR")
    if configured:
        source = Path(configured).expanduser()
        if not source.is_dir():
            raise FileNotFoundError(f"GRACE_ORIGINAL_CODE_DIR is not a directory: {source}")
        return source.resolve()
    for source in (root / "GRACE-original-code",
                   Path("D:/JUNIOR/LabThayTho/GRACE-original-code"),
                   Path("/mnt/d/JUNIOR/LabThayTho/GRACE-original-code")):
        if source.is_dir():
            return source.resolve()
    return None


def local_paper_hash(root: Path) -> str | None:
    """Record the source paper when present without making it a run dependency."""
    source = original_source_dir(root)
    paper = next(source.glob("*.pdf"), None) if source else None
    return file_hash(paper) if paper is not None else None


def cpg_content_hash(path: Path) -> str:
    """Hash original CPG bytes, including when stored losslessly as gzip."""
    if path.suffix!=".gz":
        return file_hash(path)
    h=hashlib.sha256()
    with gzip.open(path,"rb") as stream:
        for chunk in iter(lambda:stream.read(64*1024),b""):
            h.update(chunk)
    return h.hexdigest()


def iter_jsonl(path: Path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def read_jsonl(path: Path) -> list[dict]:
    return list(iter_jsonl(path))


def exclusive_stage(method):
    """Serialize resource-heavy stages across runs sharing a lock directory."""
    @wraps(method)
    def guarded(self, *args, **kwargs):
        if getattr(self, "_stage_active", False):
            return method(self, *args, **kwargs)
        lock_cache = getattr(self, "lock_cache", self.cache)
        lock_cache.mkdir(parents=True, exist_ok=True)
        path = lock_cache / ".pipeline.lock"
        wait_for_lock = getattr(self.cfg, "wait_for_shared_pipeline", True)
        wait_message_shown = False
        with path.open("a+b") as lock:
            if os.name == "nt":
                import msvcrt
                lock.seek(0, 2)
                if lock.tell() == 0:
                    lock.write(b" ")
                    lock.flush()
                lock.seek(0)
                while True:
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError as exc:
                        if not wait_for_lock:
                            raise RuntimeError("Another reproduction pipeline is running. Stop it before starting a second notebook/batch.") from exc
                        if not wait_message_shown:
                            print("Waiting for the shared pipeline lock; this run will continue when the active stage finishes.", flush=True)
                            wait_message_shown = True
                        time.sleep(5)
            else:
                import fcntl
                while True:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError as exc:
                        if not wait_for_lock:
                            raise RuntimeError("Another reproduction pipeline is running. Stop it before starting a second notebook/batch.") from exc
                        if not wait_message_shown:
                            print("Waiting for the shared pipeline lock; this run will continue when the active stage finishes.", flush=True)
                            wait_message_shown = True
                        time.sleep(5)
            self._stage_active = True
            try:
                return method(self, *args, **kwargs)
            finally:
                self._stage_active = False
                if os.name == "nt":
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(lock, fcntl.LOCK_UN)
    return guarded


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    temporary.replace(path)


def read_graph_feature(path: Path) -> dict:
    opener=gzip.open if path.suffix==".gz" else open
    with opener(path,"rt",encoding="utf-8") as handle:
        feature=json.load(handle)
    expected=feature.get("feature_sha256")
    if expected!=fingerprint({k:v for k,v in feature.items() if k!="feature_sha256"}):
        raise ValueError("Graph feature content fingerprint mismatch")
    return feature


def write_graph_feature(path: Path,feature: dict) -> None:
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+".tmp")
    with gzip.open(temporary,"wt",encoding="utf-8",compresslevel=3) as handle:
        json.dump(feature,handle,ensure_ascii=False,sort_keys=True)
    temporary.replace(path)


def read_response_checkpoint(path: Path) -> list[dict]:
    if not path.is_file(): return []
    lines=path.read_bytes().splitlines(keepends=True)
    rows=[]
    for i,line in enumerate(lines):
        if not line.strip(): continue
        try:
            rows.append(json.loads(line))
        except (json.JSONDecodeError,UnicodeDecodeError):
            if i==len(lines)-1 and not line.endswith(b"\n"):
                write_jsonl(path,rows)
                break
            raise ValueError(f"Corrupt inference checkpoint at line {i+1}")
    return rows


def fingerprint(value: Any) -> str:
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def identity(rows: list[dict]) -> str:
    return fingerprint([(r["record_id"], r["code_sha256"]) for r in rows])


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def local_path(value: str, root: Path = ROOT) -> Path:
    """Map stored Windows/WSL paths to the current checkout, not another host."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Stored artifact path must be a non-empty string")
    normalized = value.replace("\\", "/")
    marker = "/Graduation-Project/"
    if marker in normalized:
        return root / "Graduation-Project" / normalized.split(marker, 1)[1]
    return Path(value)


@dataclass(frozen=True)
class Config:
    variant: str = "code"
    dataset: str = "devign"
    split: str = "validation"
    root: Path = ROOT
    semantic_top_k: int = 5
    lexical_weight: float = 0.7
    whitening_dim: int = 256
    tsne_dim: int = 2
    tsne_perplexity: float = 30.0
    tsne_iterations: int = 1000
    batch_size: int = 4
    workers: int = 1
    inference_workers: int = 10
    joern_shard_index: int = 0
    joern_shard_count: int = 1
    model_dir: str | None = None
    max_targets: int | None = None
    reuse_legacy_reveal_test_embeddings: bool = False

    def validate(self):
        if self.batch_size < 1 or self.workers < 1 or self.inference_workers < 1:
            raise ValueError("batch_size, workers and inference_workers must be positive")
        if not 1 <= self.joern_shard_count <= 128:
            raise ValueError("joern_shard_count must be between 1 and 128")
        if not 0 <= self.joern_shard_index < self.joern_shard_count:
            raise ValueError("joern_shard_index must be within joern_shard_count")
        if self.variant not in {"code", "paper"} or self.dataset not in {"devign", "reveal"} or self.split not in {"validation", "test"}:
            raise ValueError("Unsupported reproduction profile/dataset/split")
        if not 1 <= self.semantic_top_k <= 50 or not 0 <= self.lexical_weight <= 1:
            raise ValueError("Invalid frozen retrieval parameters")
        if self.split == "test" and self.max_targets is not None:
            raise ValueError("Frozen test must use the complete cohort")
        if self.max_targets is not None and self.max_targets < 1:
            raise ValueError("max_targets must be positive")
        if self.reuse_legacy_reveal_test_embeddings and not (self.dataset == "reveal" and self.split == "test"):
            raise ValueError("Legacy embedding reuse is available only for the full ReVeal test split")


class Pipeline:
    def __init__(self, config: Config):
        config.validate()
        self.cfg = config
        self.root = config.root.resolve()
        from run_readiness import load_vertex_environment
        load_vertex_environment(self.root)
        self.grad = self.root / "Graduation-Project"
        self.ablation = self.grad / "Ablation_V2"
        self.contract_dir = self.ablation / config.dataset.capitalize() / "Contract"
        self.contract_path = self.grad / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml"
        import yaml
        self.contract = yaml.safe_load(self.contract_path.read_text(encoding="utf-8"))
        if self.contract["contract_version"] != "evaluation_contract_v2":
            raise ValueError("Unsupported evaluation contract")
        snapshot = self.contract_dir / "evaluation_contract.yaml"
        if file_hash(snapshot) != file_hash(self.contract_path):
            raise ValueError("Dataset contract snapshot differs from shared contract")
        rp = self.contract["retrieval_pool"]
        if rp["source"] != "train" or rp["candidate_pool_size"] != 50 or rp["demonstration_policy"] != "same_initial_top_50_candidates_for_all_methods":
            raise ValueError("Unsupported candidate-pool contract")
        self.base = load_module(self.ablation / config.dataset.capitalize() / "Ablations" / "Full-cai-tien" / "full_cai_tien_pipeline.py", "reproduction_base_" + config.dataset)
        self.base_config = self.base.PipelineConfig(root=self.root, dataset=config.dataset, split=config.split, run_inference=False)
        # Reveal Full currently hard-codes test. Resolve its paths using test,
        # then materialize validation from the pinned canonical adapter below.
        path_config = self.base_config
        if config.dataset == "reveal" and config.split == "validation":
            path_config = self.base.PipelineConfig(root=self.root, dataset="reveal", split="test", run_inference=False)
        self.paths = self.base.paths(path_config)
        folder = "Reproduced-Code-Based" if config.variant == "code" else "Reproduced-Paper-Based"
        name = config.split if config.max_targets is None else f"{config.split}_smoke_{config.max_targets}"
        if config.joern_shard_count > 1:
            name += f"_joern_shard_{config.joern_shard_index:03d}_of_{config.joern_shard_count:03d}"
        name += "_v3"
        self.output = self.ablation / folder / config.dataset / name
        self.cache = self.ablation / "Reproduced-Code-Based" / "shared_cache"
        self.template_path = self.contract_dir / "prompt_template.txt"
        self.manifest_path = self.grad / "Grace-with-filters-v2" / "[CONTRACT]" / "datasets" / "dataset_manifest.json"
        self.dataset_manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.canonical = load_module(self.grad / "Grace-with-filters-v2" / "[src]" / "_shared" / "delta_common.py", "reproduction_canonical")
        if config.dataset == "reveal" and config.split == "validation":
            target_dir = self.cache / "canonical" / "reveal_validation"
            self.paths.update(targets=target_dir/"targets.jsonl", labels=target_dir/"sealed_labels.jsonl", output=self.ablation/"Reveal"/"Ablations"/"Full-cai-tien"/"validation", cpg=target_dir/"no_previous_graphs.jsonl")

    def load_rows(self) -> tuple[list[dict], list[dict]]:
        """Read target labels only later in the evaluator; verify bytes first."""
        import pyarrow.parquet as pq
        entry = next(e for e in self.dataset_manifest["files"] if e["dataset"] == self.cfg.dataset and e["split"] == "train")
        train_path = self.manifest_path.parent / entry["path"]
        if file_hash(train_path) != entry["sha256"]:
            raise ValueError("Pinned train parquet hash mismatch")
        if self.cfg.dataset == "reveal" and self.cfg.split == "validation":
            rows = self.canonical.load_targets("reveal", "validation", include_sealed_label=True)
            public = [{"record_id":r["record_id"],"dataset":"reveal","split":"validation","code":r["code"],"code_sha256":digest(r["code"])} for r in rows]
            write_jsonl(self.paths["targets"], public)
            write_jsonl(self.paths["labels"], [{"record_id":r["record_id"],"sealed_label":int(r["sealed_label"])} for r in rows])
        targets = read_jsonl(self.paths["targets"])
        self.base.validate_target_rows(targets, self.base_config)
        if self.cfg.split == "test":
            self.base.validate_fixed_test_manifest(self.base_config, self.paths, len(targets))
        # Validate target code and IDs against the pinned parquet too. This
        # catches an incorrectly labelled source manifest, not just its checksum.
        split_entry = next(e for e in self.dataset_manifest["files"] if e["dataset"] == self.cfg.dataset and e["split"] == self.cfg.split)
        split_path = self.manifest_path.parent / split_entry["path"]
        if file_hash(split_path) != split_entry["sha256"]:
            raise ValueError("Pinned target parquet hash mismatch")
        import yaml
        adapter = yaml.safe_load((self.manifest_path.parent / "canonical_schema.yaml").read_text(encoding="utf-8"))["adapters"][self.cfg.dataset]
        raw_by_code = Counter()
        for batch in pq.ParquetFile(split_path).iter_batches(batch_size=128, columns=[adapter["code"]], use_threads=False):
            raw_by_code.update(digest(str(r[adapter["code"]])) for r in batch.to_pylist())
        del batch
        observed = Counter(t["code_sha256"] for t in targets)
        if observed - raw_by_code:
            raise ValueError("Target samples do not belong to pinned dataset split")
        if self.cfg.split == "test" and observed != raw_by_code:
            raise ValueError("Frozen test does not cover exactly the pinned split")
        canonical_public={r["record_id"]:r["code_sha256"] for r in self.canonical.load_targets(self.cfg.dataset,self.cfg.split)}
        if any(canonical_public.get(t["record_id"])!=t["code_sha256"] for t in targets):
            raise ValueError("Target IDs/code hashes differ from canonical adapter")
        del canonical_public, raw_by_code
        train = self.canonical.load_targets(self.cfg.dataset,"train",include_sealed_label=True)
        if len(train) != entry["rows"] or len({r["record_id"] for r in train}) != len(train):
            raise ValueError("Train count or IDs do not match the pinned snapshot")
        for r in train:
            if digest(r["code"]) != r["code_sha256"] or r["sealed_label"] not in (0, 1):
                raise ValueError("Invalid canonical train record")
        if self.cfg.max_targets is not None:
            targets = targets[:self.cfg.max_targets]
        return targets, train

    def graph_sources(self, targets: list[dict]) -> tuple[dict[str, Path], dict]:
        graphs_path = self.paths["cpg"]
        # Existing CPG index rows contain large node/edge payloads. Retain only
        # the three provenance fields needed here, never every graph in RAM.
        wanted = {t["record_id"] for t in targets}
        seen, by_id = set(), {}
        for row in iter_jsonl(graphs_path) if graphs_path.is_file() else ():
            rid = row["record_id"]
            if rid in seen:
                raise ValueError("Duplicate stored graph IDs")
            seen.add(rid)
            if rid in wanted:
                by_id[rid] = {key: row.get(key) for key in ("record_id", "code_sha256", "source_cpg")}
        row = None
        # New exports keep a small provenance index shared by Code/Paper.
        repaired_path = self.cache / "cpg_sources" / f"{self.cfg.dataset}_{self.cfg.split}.jsonl"
        repaired = {r["record_id"]:r for r in iter_jsonl(repaired_path)} if repaired_path.is_file() else {}
        recovered_paths = 0
        approved, failures = {}, Counter()
        for t in targets:
            row = by_id.get(t["record_id"])
            fresh = repaired.get(t["record_id"])
            options = []
            for entry in (row, fresh):
                if entry and entry.get("code_sha256") == t["code_sha256"]:
                    value = entry.get("source_cpg")
                    if isinstance(value, str) and value.strip():
                        options.append(local_path(value, self.root))
            # The legacy Devign exporter used this deterministic card but did
            # not always write its path into the JSON. Verify bytes, never guess.
            options.extend((graphs_path.parent/"cpg"/digest(t["record_id"])[:24]/"target.bin",
                            self.cache/"joern"/t["code_sha256"]/"target.bin",
                            self.cache/"joern"/t["code_sha256"]/"target.bin.gz"))
            reason = "missing_or_invalid_source_cpg"
            binary = None
            for candidate in dict.fromkeys(options):
                source = candidate.parent / "target.c"
                if not candidate.is_file() or candidate.stat().st_size == 0 or not source.is_file():
                    continue
                if file_hash(source) != t["code_sha256"]:
                    reason = "source_bytes_mismatch"
                    continue
                binary = candidate
                break
            if binary is None:
                failures[reason] += 1
                continue
            if not row or not row.get("source_cpg"):
                recovered_paths += 1
            approved[t["code_sha256"]] = binary
        return approved, {
            "graph_index": str(graphs_path), "graph_index_sha256": file_hash(graphs_path) if graphs_path.is_file() else None,
            "target_count": len(targets), "approved_target_records": len(targets) - sum(failures.values()),
            "approved_unique_code_binaries": len(approved), "rejection_reasons": dict(failures),
            "recovered_missing_paths": recovered_paths, "shared_provenance_index":str(repaired_path),
            "stored_pdg_is_not_whole_cpg": True,
            "action": "Reuse matching binary; export complete graph/AST; never use sliced GraphVerb as original graph.",
        }

    @exclusive_stage
    def audit(self) -> dict:
        targets, train = self.load_rows()
        _, graphs = self.graph_sources(targets)
        report = {
            "schema": SCHEMA, "variant": self.cfg.variant, "dataset": self.cfg.dataset, "split": self.cfg.split,
            "contract_sha256": file_hash(self.contract_path), "dataset_manifest_sha256": file_hash(self.manifest_path),
            "target_count": len(targets), "train_count": len(train), "target_identity": identity(targets), "train_identity": identity(train),
            "train_target_exact_code_overlap": len({t["code_sha256"] for t in targets} & {t["code_sha256"] for t in train}),
            "same_code_candidates_excluded": True, "graph_reuse": graphs,
            "legacy_codet5_cache": ("ReVeal test vectors are enabled by user assumption; runtime verifies ordered code hashes, encoder notebook pooling, and tokenizer files. Model weight revision remains unverified." if self.cfg.reuse_legacy_reveal_test_embeddings else "Rejected: positional arrays have no immutable per-vector ID/code-hash/model manifest; equal row counts are insufficient."),
            "legacy_codet5_reuse_enabled": self.cfg.reuse_legacy_reveal_test_embeddings,
            "legacy_simsbt": "Tree-sitter sequences with hashes may match data but are not Joern AST-type SimSBT; not silently substituted.",
            "legacy_graphverb": "Sliced/verbalized graph is C5/C6; excluded from original baseline prompt even when source hashes match.",
            "all_disabled_is_original": False,
            "reason": "No-C1 uses code Jaccard; No-C5 removes graph; No-C6 still verbalizes it; native GRACE retrieval and raw CPG need explicit replacements.",
            "status": "audited_not_inferred",
        }
        report["contract_revision"]=self.contract.get("contract_revision",self.contract["contract_version"])
        report["existing_full_prompt_audit"]=self.audit_full_prompts(targets)
        write_json(self.output / "reuse_audit.json", report)
        return report

    def audit_full_prompts(self, targets: list[dict]) -> dict:
        """Check actual enhanced prompts before declaring a fair comparison."""
        path=self.paths["output"]/"prompts"/"prompts.jsonl"
        if not path.is_file():
            return {"status":"no_full_prompts","comparison_ready":False}
        policy=self.contract["prompt_context_policy"]["truncation_policy"]
        wanted={t["record_id"]:t["code_sha256"] for t in targets}
        seen=set()
        mismatches=over_nodes=over_edges=0
        max_nodes=max_edges=0
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row=json.loads(line)
                rid=row["record_id"]
                if rid not in wanted:
                    continue
                if rid in seen or row.get("code_sha256")!=wanted[rid]:
                    mismatches+=1
                seen.add(rid)
                prompt=row.get("prompt","")
                graph=prompt.split("### GRAPH CONTEXT",1)[-1].split("### REFERENCE EXAMPLES",1)[0]
                mode=None
                nodes=edges=0
                for text in graph.splitlines():
                    stripped=text.strip()
                    if stripped in {"SLICE NODES:","NODES:"}:
                        mode="nodes"
                    elif stripped in {"SLICE EDGES:","EDGES:"}:
                        mode="edges"
                    elif stripped=="SINK NODES:":
                        mode="sink"
                    elif stripped.startswith("- "):
                        if mode=="nodes": nodes+=1
                        elif mode=="edges": edges+=1
                max_nodes,max_edges=max(max_nodes,nodes),max(max_edges,edges)
                over_nodes+=nodes>int(policy["graph_nodes_max"])
                over_edges+=edges>int(policy["graph_edges_max"])
        result={"path":str(path),"sha256":file_hash(path),"prompts_seen":len(seen),"expected_targets":len(targets),"id_hash_mismatches":mismatches,"rendered_graph_nodes_max":max_nodes,"rendered_graph_edges_max":max_edges,"prompts_over_node_cap":over_nodes,"prompts_over_edge_cap":over_edges,"contract_node_cap":policy["graph_nodes_max"],"contract_edge_cap":policy["graph_edges_max"],"comparison_ready":len(seen)==len(targets) and not (mismatches or over_nodes or over_edges),"candidate_sample_pool_verification":"separate per-target check in prepare; smoke alone is not full-cohort verification"}
        result["contract_revision"]=self.contract.get("contract_revision",self.contract["contract_version"])
        result["contract_sha256"]=file_hash(self.contract_path)
        write_json(self.output/"existing_full_prompt_audit.json",result)
        return result

    def candidates(self, targets: list[dict], train: list[dict]) -> list[dict]:
        """Use Full's exact initial candidates, shared across both profiles."""
        by_id = {r["record_id"]: r for r in train}
        # ReVeal hashes identify SOURCE GROUPS, not unique rows. Reconstruct
        # actual ranked samples from pinned train in source order; never guess
        # which row an ambiguous hash-only cached candidate meant.
        cached_path = self.paths["output"] / "retrieval" / "retrievals.jsonl"
        common_key = fingerprint({"targets":identity(targets),"train":identity(train),"contract":file_hash(self.contract_path),"method":"full_initial_pool_legacy_tie_v1", "full_retrievals_sha256":file_hash(cached_path) if cached_path.is_file() else None})
        common_cache = self.cache/"candidates"/(common_key+".jsonl")
        if common_cache.is_file():
            result = read_jsonl(common_cache)
            if len(result) != len(targets):
                raise ValueError("Candidate cache count mismatch")
            for t,c in zip(targets,result):
                ids=c["initial_candidate_ids"]
                if c["record_id"]!=t["record_id"] or c["code_sha256"]!=t["code_sha256"] or len(ids)!=50 or len(set(ids))!=50:
                    raise ValueError("Candidate cache identity mismatch")
                if c["candidate_code_sha256"] != [by_id[rid]["code_sha256"] for rid in ids]:
                    raise ValueError("Candidate cache code mismatch")
                if t["code_sha256"] in c["candidate_code_sha256"]:
                    raise ValueError("Candidate cache leaked target code")
            write_jsonl(self.output/"retrieval"/"common_candidates.jsonl",result)
            return result
        wanted = {t["record_id"] for t in targets}
        cached = {r["record_id"]: {k:r.get(k) for k in ("record_id","code_sha256","initial_candidate_ids")}
                  for r in iter_jsonl(cached_path) if r["record_id"] in wanted} if cached_path.is_file() else {}
        features = None
        result = []
        for t in targets:
            old = cached.get(t["record_id"])
            ids = old.get("initial_candidate_ids") if old and old.get("code_sha256") == t["code_sha256"] else None
            origin = "verified_full_initial_candidates"
            legacy_ids = ids
            ambiguous_legacy = ids is not None and any(rid not in by_id for rid in ids)
            if ids is None or ambiguous_legacy:
                # Match the existing Full selector's label-blind pool exactly;
                # never call its class-balancing or MMR stages.
                import heapq
                if features is None:
                    features = [(r, self.base.features(r["code"])) for r in train]
                tf = self.base.features(t["code"])
                ranking = []
                for r, f in features:
                    if r["code_sha256"] == t["code_sha256"]:
                        continue
                    score = sum(w * self.base.jaccard(tf[k], f[k]) for w,k in ((0.55,"tokens"),(0.30,"calls"),(0.15,"guards")))
                    legacy_id = r["record_id"].rsplit("#",1)[0] if self.cfg.dataset=="reveal" else r["record_id"]
                    ranking.append((score, r["record_id"], legacy_id))
                chosen = heapq.nsmallest(50, ranking, key=lambda x: (-x[0], x[2]))
                ids = [rid for _,rid,_ in chosen]
                origin = "full_label_blind_pool_algorithm"
                if ambiguous_legacy:
                    if legacy_ids != [legacy_id for _,_,legacy_id in chosen]:
                        raise ValueError("Recomputed Full initial pool differs from cached pool; comparisons must rebuild Full over the new common pool")
                    origin = "full_ranked_samples_reconstructed_and_legacy_ids_verified"
            if len(ids) != 50 or len(set(ids)) != 50 or any(rid not in by_id for rid in ids):
                raise ValueError(f"Invalid common top-50 for {t['record_id']}")
            if any(by_id[rid]["code_sha256"] == t["code_sha256"] for rid in ids):
                raise ValueError("Target code leaked into candidate pool")
            result.append({"record_id": t["record_id"], "code_sha256": t["code_sha256"], "initial_candidate_ids": ids, "candidate_code_sha256":[by_id[rid]["code_sha256"] for rid in ids], "origin": origin, "legacy_initial_candidate_ids":legacy_ids if legacy_ids != ids else None})
        write_jsonl(self.output / "retrieval" / "common_candidates.jsonl", result)
        write_jsonl(common_cache,result)
        return result

    def encode(self, targets: list[dict], train: list[dict]) -> tuple[Any, dict]:
        """Real CodeT5 encoder; no Roberta random-weight fallback or naked NPZ."""
        import numpy as np
        import torch
        from transformers import AutoModelForSeq2SeqLM, RobertaTokenizer
        torch.manual_seed(42)
        np.random.seed(42)
        source = self.cfg.model_dir
        if source is None:
            snapshots = Path.home() / ".cache" / "huggingface" / "hub" / "models--Salesforce--codet5-base" / "snapshots"
            refs = snapshots.parent / "refs" / "main"
            if not refs.is_file():
                raise FileNotFoundError("Set model_dir to an existing CodeT5 checkpoint, or cache Salesforce/codet5-base once. No unpinned download is performed.")
            source = str(snapshots / refs.read_text().strip())
        model_path = Path(source).expanduser().resolve()
        weights = sorted([*model_path.glob("*.bin"), *model_path.glob("*.safetensors"), *model_path.glob("config.json"), *model_path.glob("vocab.json"), *model_path.glob("merges.txt")])
        if not weights:
            raise FileNotFoundError("CodeT5 checkpoint has no local weights/config")
        model_identity = {p.name: file_hash(p) for p in weights}
        encoder = tokenizer = device = None
        vectors,manifests=[],[]
        # Train and query caches are separate. Validation/test and both profiles
        # reuse the identical full train encodings without re-encoding them.
        legacy_vectors = None
        legacy_provenance = None
        # The original CodeT5 notebooks retained the first-token (CLS) state.
        # Use the same pooling across datasets/profiles; only ReVeal test may
        # import the old cached test matrix after its ordered-code audit.
        pooling = "cls"
        if self.cfg.reuse_legacy_reveal_test_embeddings:
            legacy_bundle = self.cache / "codet5" / "legacy_reveal_test"
            legacy_npz = legacy_bundle / "codet5_cache.npz"
            legacy_rows_path = legacy_bundle / "reveal_test_processed.json"
            legacy_notebook = legacy_bundle / "setup_and_run_wsl_reveal.ipynb"
            legacy_manifest_path = legacy_bundle / "legacy_cache_manifest.json"
            if not all(p.is_file() for p in (legacy_npz, legacy_rows_path, legacy_notebook, legacy_manifest_path)):
                raise FileNotFoundError("Bundled ReVeal test CodeT5 cache, ordered source rows, encoder notebook, or manifest is missing")
            legacy_manifest = json.loads(legacy_manifest_path.read_text(encoding="utf-8"))
            if legacy_manifest.get("npz_sha256") != file_hash(legacy_npz) or legacy_manifest.get("ordered_source_rows_sha256") != file_hash(legacy_rows_path) or legacy_manifest.get("encoder_notebook_sha256") != file_hash(legacy_notebook):
                raise ValueError("Bundled legacy ReVeal test cache failed its provenance manifest checks")
            for tokenizer_name in ("vocab.json", "merges.txt"):
                old_tokenizer_file = legacy_npz.parent / tokenizer_name
                current_tokenizer_file = model_path / tokenizer_name
                if not old_tokenizer_file.is_file() or not current_tokenizer_file.is_file() or file_hash(old_tokenizer_file) != file_hash(current_tokenizer_file) or legacy_manifest.get("tokenizer_files", {}).get(tokenizer_name) != file_hash(old_tokenizer_file):
                    raise ValueError(f"Legacy ReVeal tokenizer file differs from current CodeT5: {tokenizer_name}")
            legacy_rows = json.loads(legacy_rows_path.read_text(encoding="utf-8"))
            legacy_hashes = [digest(str(row["func"])) for row in legacy_rows]
            target_hashes = [row["code_sha256"] for row in targets]
            if legacy_hashes != target_hashes:
                raise ValueError("Legacy ReVeal test vectors do not align exactly with the canonical target order")
            with np.load(legacy_npz, allow_pickle=False) as archive:
                if "test_vecs" not in archive.files:
                    raise ValueError("Legacy CodeT5 cache has no test_vecs array")
                legacy_vectors = np.asarray(archive["test_vecs"], dtype=np.float32)
            if legacy_vectors.shape != (len(targets), int(json.loads((model_path / "config.json").read_text(encoding="utf-8"))["d_model"])) or not np.isfinite(legacy_vectors).all():
                raise ValueError("Legacy ReVeal test vectors have an invalid shape or non-finite values")
            legacy_provenance = {
                "source_npz": str(legacy_npz.relative_to(self.root)),
                "source_npz_sha256": file_hash(legacy_npz),
                "source_ordered_rows": str(legacy_rows_path.relative_to(self.root)),
                "source_ordered_rows_sha256": file_hash(legacy_rows_path),
                "bundle_manifest_sha256": file_hash(legacy_manifest_path),
                "model_revision": "unknown; cache has no model weight revision metadata",
                "model_equivalence": "assumed by user for this run; not independently verified",
                "pooling": "CLS (verified in legacy encoder notebook)",
                "legacy_encoder_notebook_sha256": file_hash(legacy_notebook),
                "tokenizer_files_verified": {name: file_hash(model_path / name) for name in ("vocab.json", "merges.txt")},
                "ordered_code_hashes_verified": len(targets),
            }
        for role,rows in (("train",train),("targets",targets)):
            if role == "targets" and legacy_vectors is not None:
                spec = {"rows": identity(rows), "checkpoint": "legacy_unverified", "architecture": "T5Encoder", "pooling": pooling, "max_length": 512, "seed": 42, "legacy_source_npz_sha256": legacy_provenance["source_npz_sha256"], "legacy_ordered_rows_sha256": legacy_provenance["source_ordered_rows_sha256"]}
            else:
                spec = {"rows": identity(rows), "checkpoint": model_identity, "architecture": "T5Encoder", "pooling": pooling, "max_length": 512, "seed": 42}
            path = self.cache / "codet5" / f"{fingerprint(spec)}.npy"
            meta = path.with_suffix(".json")
            if path.is_file() and meta.is_file():
                prior = json.loads(meta.read_text(encoding="utf-8"))
                if prior.get("spec") != spec or prior.get("sha256") != file_hash(path):
                    raise ValueError("CodeT5 cache manifest/bytes mismatch")
                group_vectors=np.load(path,allow_pickle=False,mmap_mode="r")
            else:
                if role == "targets" and legacy_vectors is not None:
                    path.parent.mkdir(parents=True,exist_ok=True)
                    temporary=path.with_suffix(".partial.npy")
                    with temporary.open("wb") as handle:
                        np.save(handle,legacy_vectors,allow_pickle=False)
                    temporary.replace(path)
                    group_vectors=np.load(path,allow_pickle=False,mmap_mode="r")
                    prior={"spec":spec,"sha256":file_hash(path),"shape":list(group_vectors.shape),"provenance":legacy_provenance}
                    write_json(meta,prior)
                    write_jsonl(path.with_suffix(".index.jsonl"),[{"record_id":r["record_id"],"code_sha256":r["code_sha256"]} for r in rows])
                else:
                    if encoder is None:
                        # CodeT5's legacy tokenizer_config can deserialize added
                        # tokens incorrectly on recent Transformers. Load the pinned
                        # vocabulary/merges directly, using that version's API.
                        import inspect
                        parameters=inspect.signature(RobertaTokenizer.__init__).parameters
                        if "vocab" in parameters:
                            tokenizer=RobertaTokenizer(vocab=str(model_path/"vocab.json"),merges=str(model_path/"merges.txt"))
                        else:
                            tokenizer=RobertaTokenizer(vocab_file=str(model_path/"vocab.json"),merges_file=str(model_path/"merges.txt"))
                        model,loading = AutoModelForSeq2SeqLM.from_pretrained(model_path, local_files_only=True, output_loading_info=True)
                        if model.config.model_type != "t5" or any(k.startswith(("encoder.","shared.")) for k in loading.get("missing_keys",[])):
                            raise ValueError("Checkpoint does not fully initialize a real CodeT5 encoder")
                        encoder = model.get_encoder().eval()
                        del model  # Release decoder and LM head before encoding batches.
                        gc.collect()
                        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
                        encoder.to(device)
                    path.parent.mkdir(parents=True,exist_ok=True)
                    temporary=path.with_suffix(".partial.npy")
                    group_vectors=np.lib.format.open_memmap(temporary, mode="w+", dtype="float32", shape=(len(rows),encoder.config.d_model))
                    for start in range(0,len(rows),self.cfg.batch_size):
                        inputs=tokenizer([r["code"] for r in rows[start:start+self.cfg.batch_size]],padding=True,truncation=True,max_length=512,return_tensors="pt").to(device)
                        with torch.inference_mode():
                            hidden=encoder(**inputs).last_hidden_state
                            if pooling == "cls":
                                vec=hidden[:,0,:].cpu().numpy()
                            else:
                                mask=inputs["attention_mask"].unsqueeze(-1).to(hidden.dtype)
                                vec=((hidden*mask).sum(1)/mask.sum(1).clamp(min=1)).cpu().numpy()
                        group_vectors[start:start+len(vec)]=vec
                        # `mask` is only created by mean pooling; CLS pooling
                        # leaves it undefined.
                        if pooling != "cls":
                            del mask
                        del inputs, hidden, vec
                        if start%(self.cfg.batch_size*100)==0:
                            print(f"CodeT5 {role} {start}/{len(rows)} on {device}",flush=True)
                    group_vectors.flush()
                    del group_vectors
                    temporary.replace(path)
                    group_vectors=np.load(path,allow_pickle=False,mmap_mode="r")
                    prior={"spec":spec,"sha256":file_hash(path),"shape":list(group_vectors.shape),"model_dir":str(model_path),"device":str(device)}
                    write_json(meta,prior)
                    write_jsonl(path.with_suffix(".index.jsonl"),[{"record_id":r["record_id"],"code_sha256":r["code_sha256"]} for r in rows])
            if group_vectors.shape[0]!=len(rows) or not np.isfinite(group_vectors).all():
                raise ValueError("Invalid CodeT5 cache")
            vectors.append(group_vectors)
            manifests.append(prior)
        del encoder, tokenizer
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return np.vstack(vectors),{"pooling":pooling,"train":manifests[0],"targets":manifests[1]}

    def semantic_candidates(self, vectors, targets, train, candidates) -> list[dict]:
        import numpy as np
        n = len(train)
        spec={"variant":self.cfg.variant,"vectors_sha256":digest(vectors.tobytes()),"train_count":n,"whitening_dim":self.cfg.whitening_dim,"tsne_dim":self.cfg.tsne_dim,"tsne_perplexity":self.cfg.tsne_perplexity,"tsne_iterations":self.cfg.tsne_iterations,"seed":42}
        projection_path=self.cache/"projections"/(fingerprint(spec)+".npy")
        projection_meta=projection_path.with_suffix(".json")
        if projection_path.is_file() and projection_meta.is_file():
            meta=json.loads(projection_meta.read_text(encoding="utf-8"))
            if meta["spec"]!=spec or meta["sha256"]!=file_hash(projection_path):
                raise ValueError("Projection cache identity mismatch")
            projected=np.load(projection_path,allow_pickle=False)
        elif self.cfg.variant == "code":
            # Author whitening parameters are not shipped. Fit the recorded
            # reconstruction on TRAIN ONLY, including when targets are a subset.
            mean = vectors[:n].mean(0)
            covariance = np.cov(vectors[:n].astype("float64"), rowvar=False)
            u, singular, _ = np.linalg.svd(covariance)
            dim = min(self.cfg.whitening_dim, vectors.shape[1])
            kernel = u[:, :dim] / np.sqrt(np.maximum(singular[:dim], 1e-12))
            projected = (vectors - mean) @ kernel
            projected /= np.maximum(np.linalg.norm(projected, axis=1, keepdims=True), 1e-12)
        else:
            from sklearn.manifold import TSNE
            # t-SNE has no transform. This is explicitly transductive on code
            # features only, on the complete current cohort, with labels sealed.
            projected = TSNE(n_components=self.cfg.tsne_dim, perplexity=min(self.cfg.tsne_perplexity, len(vectors)-1), random_state=42, max_iter=self.cfg.tsne_iterations, init="pca", learning_rate="auto", method="barnes_hut").fit_transform(vectors)
        if projected.shape[0]!=len(vectors) or not np.isfinite(projected).all():
            raise ValueError("Invalid semantic projection")
        if not projection_meta.is_file():
            projection_path.parent.mkdir(parents=True,exist_ok=True)
            np.save(projection_path,projected,allow_pickle=False)
            write_json(projection_meta,{"spec":spec,"sha256":file_hash(projection_path)})
        lookup = {r["record_id"]: i for i,r in enumerate(train)}
        result = []
        for j, (t, c) in enumerate(zip(targets, candidates)):
            ids = c["initial_candidate_ids"]
            indices = [lookup[rid] for rid in ids]
            if self.cfg.variant == "code":
                scores = projected[indices] @ projected[n+j]
                ranked = sorted(zip(ids, scores.tolist()), key=lambda x: (-x[1], x[0]))
            else:
                scores = np.linalg.norm(projected[indices] - projected[n+j], axis=1)
                ranked = sorted(zip(ids, scores.tolist()), key=lambda x: (x[1], x[0]))
            result.append({**c, "semantic_candidates": [{"record_id":rid,"semantic_score":score} for rid,score in ranked[:self.cfg.semantic_top_k]]})
        write_jsonl(self.output / "retrieval" / "semantic_candidates.jsonl", result)
        return result

    def graph_feature(self, row: dict, approved: dict[str, Path]) -> dict:
        """Run Joern on native Linux scratch; publish verified durable artifacts."""
        code_hash = row["code_sha256"]
        card = self.cache / "joern" / code_hash
        feature_path = card / "features.json.gz"
        existing = feature_path if feature_path.is_file() else card/"features.json"
        if existing.is_file():
            feature = read_graph_feature(existing)
            feature_digest = feature.pop("feature_sha256", None)
            if feature.get("code_sha256") != code_hash or feature_digest != fingerprint(feature):
                raise ValueError("Joern feature cache fingerprint mismatch")
            # Legacy GRACE notebooks retained Joern node/edge text and
            # SimSBT, but not the original CPG binary. Keep those artifacts
            # usable as explicitly marked compatibility features; never
            # present them as a whole-CPG v3 export.
            if feature.get("schema") == "joern_legacy_text_v1":
                provenance = feature.get("legacy_provenance", {})
                if not provenance.get("source_cache_sha256") or not feature.get("simsbt_method"):
                    raise ValueError("Legacy Joern feature is missing its source-cache provenance")
                return feature | {"feature_sha256": feature_digest}
            if file_hash(local_path(feature["source_cpg"], self.root)) != feature["source_cpg_sha256"]:
                raise ValueError("Joern source CPG changed")
            if feature.get("schema") == "joern_whole_graph_v3":
                return feature | {"feature_sha256": feature_digest}
        card.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(card).free < 1024**3:
            raise RuntimeError("Less than 1 GB free disk; preparation stopped with reusable checkpoints intact")
        # Joern creates/reads many small files. Keep all its input, binary and
        # GraphML IO off /mnt/c; only verified compact artifacts cross to it.
        if os.name == "nt":
            working = card
        else:
            work_root = Path(os.environ.get("GRACE_JOERN_WORK_DIR", "/home/yungn/grace-cpg-work")).expanduser().resolve()
            if work_root == Path("/"):
                raise ValueError("Joern work directory must be a dedicated directory")
            working = work_root / code_hash
            working.resolve().relative_to(work_root)
        working.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(working).free < 1024**3:
            raise RuntimeError("Less than 1 GB free on Joern scratch filesystem")
        home = Path(os.environ.get("JOERN_HOME", "/home/yungn/tools/joern/y/joern-cli"))
        source, binary = working/"target.c", working/"target.bin"
        native_valid = (binary.is_file() and binary.stat().st_size > 0 and source.is_file()
                        and file_hash(source) == code_hash)
        prior_binary = approved.get(code_hash)
        reused = native_valid or prior_binary is not None
        if not native_valid:
            source.write_bytes(row["code"].encode("utf-8"))
            if prior_binary is not None:
                if prior_binary.resolve() != binary.resolve():
                    opener=gzip.open if prior_binary.suffix==".gz" else open
                    with opener(prior_binary,"rb") as original, binary.open("wb") as staged:
                        shutil.copyfileobj(original,staged,64*1024)
                    if file_hash(binary) != cpg_content_hash(prior_binary):
                        raise ValueError("Staged CPG binary differs from verified original")
            else:
                if binary.is_file():
                    binary.unlink()  # Only the exact scratch binary owned here.
                run_tool(home/"joern-parse", [str(source),"--output",str(binary)])
        # Each attempt gets a new export directory so partial exports are never
        # mistaken for successful output after an interrupted process.
        import uuid
        graphml = working/("export-"+uuid.uuid4().hex)/"export.xml"
        try:
            run_tool(home/"joern-export", ["--repr","all","--format","graphml","--out",str(graphml.parent),str(binary)])
        except RuntimeError:
            if not reused:
                raise
            source.write_bytes(row["code"].encode("utf-8"))
            binary.unlink()
            run_tool(home/"joern-parse", [str(source),"--output",str(binary)])
            reused = False
            graphml = working/("export-"+uuid.uuid4().hex)/"export.xml"
            run_tool(home/"joern-export", ["--repr","all","--format","graphml","--out",str(graphml.parent),str(binary)])
        if not graphml.is_file():
            matches = [*graphml.parent.glob("*.graphml"),*graphml.parent.glob("*.xml")]
            if len(matches) != 1:
                raise RuntimeError(f"No unique GraphML export: {working}")
            graphml = matches[0]
        feature = parse_graphml(graphml)
        binary_hash = file_hash(binary)
        # Retain portable durable provenance in the existing shared cache.
        # Linux scratch can be removed later without breaking these manifests.
        durable_binary = card/"target.bin.gz"
        temporary = card/"target.bin.tmp.gz"
        with binary.open("rb") as original, temporary.open("wb") as stored:
            with gzip.GzipFile(filename="",mode="wb",fileobj=stored,compresslevel=6,mtime=0) as compressed:
                shutil.copyfileobj(original,compressed,64*1024)
        if cpg_content_hash(temporary) != binary_hash:
            raise ValueError("Published compressed CPG changed original bytes")
        temporary.replace(durable_binary)
        (card/"target.c").write_bytes(row["code"].encode("utf-8"))
        feature.update({"schema":"joern_whole_graph_v3","code_sha256":code_hash,
                        "source_cpg":str(durable_binary),"source_cpg_sha256":file_hash(durable_binary),
                        "source_cpg_storage":"gzip","source_cpg_uncompressed_sha256":binary_hash,
                        "graphml_sha256":file_hash(graphml),"binary_reused":reused,
                        "joern_work_dir":str(working),"joern_native_linux_scratch":os.name!="nt"})
        feature["feature_sha256"] = fingerprint(feature)
        write_graph_feature(feature_path, feature)
        if read_graph_feature(feature_path)["feature_sha256"]!=feature["feature_sha256"]:
            raise ValueError("Published graph feature verification failed")
        if working.resolve()!=card.resolve():
            # Remove only this owned scratch folder after BOTH the compressed
            # CPG and complete graph feature have been verified and published.
            resolved=working.resolve()
            resolved.relative_to(work_root.resolve())
            if resolved==work_root.resolve() or not re.fullmatch(r"[0-9a-f]{64}",resolved.name):
                raise ValueError("Unsafe Joern scratch cleanup path")
            shutil.rmtree(resolved)
        else:
            graphml.resolve().relative_to(card.resolve())
            graphml.unlink()
            binary.resolve().relative_to(card.resolve())
            binary.unlink()
        return feature

    @exclusive_stage
    def export_cpgs(self, progress=None) -> dict:
        """Export complete target CPGs without encoding or inference requests."""
        targets, train = self.load_rows()
        del train
        approved, reuse = self.graph_sources(targets)
        index = self.cache/"cpg_sources"/f"{self.cfg.dataset}_{self.cfg.split}.jsonl"
        rows = []
        counts = Counter()
        batch_started = time.monotonic()
        for number, target in enumerate(targets, 1):
            graph = self.graph_feature(target, approved)
            binary = local_path(graph["source_cpg"], self.root)
            source = binary.parent/"target.c"
            if not source.is_file() or file_hash(source) != target["code_sha256"]:
                raise ValueError("Exported CPG source does not match the canonical target")
            record = {"record_id":target["record_id"],"code_sha256":target["code_sha256"],
                      "source_cpg":str(binary),"source_cpg_sha256":graph["source_cpg_sha256"],
                      "source_cpg_storage":graph.get("source_cpg_storage","raw"),
                      "source_cpg_uncompressed_sha256":graph.get("source_cpg_uncompressed_sha256",graph["source_cpg_sha256"]),
                      "feature_sha256":graph["feature_sha256"],"feature_schema":graph["schema"],
                      "graph_status":graph["graph_status"],"node_count":len(graph["nodes"]),
                      "edge_count":len(graph["edges"]),"simsbt_count":len(graph["simsbt"])}
            rows.append(record)
            counts[graph["graph_status"]] += 1
            if number % 5 == 0 or number == len(targets):
                write_jsonl(index, rows)
                status={"status":"running","dataset":self.cfg.dataset,"split":self.cfg.split,
                        "processed":number,"total":len(targets),"graph_status_counts":dict(counts),
                        "provenance_index":str(index),"last_record_id":target["record_id"],
                        "last_batch_seconds":round(time.monotonic()-batch_started,3),"last_batch_size":min(number,5)}
                print(f"CPG {self.cfg.dataset}/{self.cfg.split}: {number}/{len(targets)} {dict(counts)}",flush=True)
                if progress: progress(status)
                batch_started = time.monotonic()
        report={"status":"complete","dataset":self.cfg.dataset,"split":self.cfg.split,
                "processed":len(rows),"total":len(targets),"graph_status_counts":dict(counts),
                "target_identity":identity(targets),"contract_sha256":file_hash(self.contract_path),
                "provenance_index":str(index),"provenance_sha256":file_hash(index),"reuse_audit":reuse,
                "graph_coverage":sum(bool(r["node_count"] and r["edge_count"]) for r in rows)/len(rows)}
        write_json(self.output/"cpg_export_manifest.json",report)
        if progress: progress(report)
        return report

    @exclusive_stage
    def rebuild_full_retrievals(self) -> dict:
        """Rebuild the Reveal Full baseline retrievals/prompts under the current pool schema."""
        if self.cfg.dataset != "reveal" or self.cfg.split != "test":
            raise ValueError("Full retrieval rebuild is currently defined only for the frozen ReVeal test cohort")
        config = self.base.PipelineConfig(root=self.root, dataset="reveal", split="test",
                                          workers=self.cfg.workers, run_inference=False)
        prior = os.environ.get("ALLOW_TEST_AFTER_FREEZE")
        os.environ["ALLOW_TEST_AFTER_FREEZE"] = "1"
        try:
            result = self.base.run_pipeline(config)
        finally:
            if prior is None:
                os.environ.pop("ALLOW_TEST_AFTER_FREEZE", None)
            else:
                os.environ["ALLOW_TEST_AFTER_FREEZE"] = prior
        paths = self.base.paths(config)
        retrievals = paths["output"] / "retrieval" / "retrievals.jsonl"
        return {"status": result.get("status"), "target_count": result.get("target_count"),
                "retrieval_schema_version": self.base.RETRIEVAL_SCHEMA_VERSION,
                "retrievals": str(retrievals), "retrievals_sha256": file_hash(retrievals),
                "prompts": result.get("artifacts", {}).get("prompts"),
                "inference_run": False}

    def write_joern_shard(self, required_hashes: list[str], assigned_hashes: list[str],
                          graph_index: dict, targets: list[dict], train: list[dict],
                          candidates: list[dict], semantic: list[dict]) -> dict:
        shard_index, shard_count = self.cfg.joern_shard_index, self.cfg.joern_shard_count
        candidate_identity = fingerprint([(r["record_id"], r["initial_candidate_ids"]) for r in candidates])
        semantic_identity = fingerprint([(r["record_id"], [x["record_id"] for x in r["semantic_candidates"]])
                                         for r in semantic])
        manifest = {
            "schema": "joern-shard-v1", "dataset": self.cfg.dataset, "split": self.cfg.split,
            "variant": self.cfg.variant, "shard_index": shard_index, "shard_count": shard_count,
            "partition": "int(code_sha256[:16], 16) modulo shard_count",
            "target_identity": identity(targets), "train_identity": identity(train),
            "contract_sha256": file_hash(self.contract_path),
            "candidate_identity": candidate_identity, "semantic_identity": semantic_identity,
            "required_code_hashes": required_hashes,
            "required_code_hashes_sha256": fingerprint(required_hashes),
            "assigned_code_hashes": assigned_hashes,
            "features": [graph_index[h] for h in assigned_hashes],
            "pipeline_sha256": file_hash(Path(__file__)),
        }
        job_fields = ("dataset", "split", "variant", "shard_count", "target_identity", "train_identity",
                      "contract_sha256", "candidate_identity", "semantic_identity",
                      "required_code_hashes_sha256", "pipeline_sha256")
        manifest["job_identity"] = fingerprint({key: manifest[key] for key in job_fields})
        self.output.mkdir(parents=True, exist_ok=True)
        manifest_path = self.output / "joern_shard_manifest.json"
        write_json(manifest_path, manifest)
        archive = self.output / f"joern_shard_{shard_index:03d}_of_{shard_count:03d}.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as bundle:
            bundle.writestr("joern_shard_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
            for code_hash in assigned_hashes:
                card = self.cache / "joern" / code_hash
                for name in ("features.json.gz", "target.bin.gz", "target.c"):
                    path = card / name
                    if not path.is_file():
                        raise FileNotFoundError(f"Shard artifact is missing: {path}")
                    bundle.write(path, f"joern/{code_hash}/{name}")
        return {"status": "joern_shard_complete", "shard_index": shard_index,
                "shard_count": shard_count, "assigned_count": len(assigned_hashes),
                "required_count": len(required_hashes), "manifest": str(manifest_path),
                "archive": str(archive), "job_identity": manifest["job_identity"]}

    @exclusive_stage
    def prepare(self) -> dict:
        audit = self.audit()
        targets, train = self.load_rows()
        candidates = self.candidates(targets, train)
        vectors, vector_meta = self.encode(targets, train)
        semantic = self.semantic_candidates(vectors, targets, train, candidates)
        del vectors
        gc.collect()
        train_by_id = {r["record_id"]:r for r in train}
        needed = {r["code_sha256"]:r for r in targets}
        for s in semantic:
            for candidate in s["semantic_candidates"]:
                row = train_by_id[candidate["record_id"]]
                needed[row["code_sha256"]] = row
        required_hashes = sorted(needed)
        if self.cfg.joern_shard_count > 1:
            assigned_hashes = [code_hash for code_hash in required_hashes
                               if int(code_hash[:16], 16) % self.cfg.joern_shard_count == self.cfg.joern_shard_index]
            needed = {code_hash: needed[code_hash] for code_hash in assigned_hashes}
        else:
            assigned_hashes = required_hashes
        approved, _ = self.graph_sources(targets)
        # Worker results retain only small summaries, not every graph in RAM.
        def ensure(row):
            graph=self.graph_feature(row,approved)
            return {"code_sha256":row["code_sha256"],"feature_sha256":graph["feature_sha256"],"nodes":len(graph["nodes"]),"edges":len(graph["edges"])}
        graph_index={}
        if self.cfg.joern_shard_count > 1:
            print(f"Joern features: shard {self.cfg.joern_shard_index}/{self.cfg.joern_shard_count}; "
                  f"{len(needed)}/{len(required_hashes)} unique code records",flush=True)
        else:
            print(f"Joern features: {len(needed)} unique code records",flush=True)
        with ThreadPoolExecutor(max_workers=self.cfg.workers) as pool:
            for i,summary in enumerate(pool.map(ensure,needed.values()),1):
                graph_index[summary["code_sha256"]]=summary
                if i%25==0 or i==len(needed):
                    print(f"Joern features: {i}/{len(needed)}",flush=True)
        if self.cfg.joern_shard_count > 1:
            return self.write_joern_shard(required_hashes, assigned_hashes, graph_index,
                                          targets, train, candidates, semantic)
        write_jsonl(self.output/"graph_feature_index.jsonl",list(graph_index.values()))
        from functools import lru_cache
        @lru_cache(maxsize=2)
        def graph_for(code_hash):
            card=self.cache/"joern"/code_hash
            path=card/"features.json.gz"
            graph=read_graph_feature(path if path.is_file() else card/"features.json")
            if graph.get("feature_sha256")!=graph_index[code_hash]["feature_sha256"]:
                raise ValueError("Graph changed after its preparation audit")
            return graph
        graph_coverage=sum(bool(graph_index[t["code_sha256"]]["nodes"] and graph_index[t["code_sha256"]]["edges"]) for t in targets)/len(targets)
        write_json(self.output/"graph_coverage.json",{"target_count":len(targets),"coverage":graph_coverage,"minimum_for_graph_claim":0.95,"empty_graph_policy":"retain target; explicit unavailable context; zero syntactic similarity, never fabricated AST"})
        if self.cfg.max_targets is None and graph_coverage<0.95:
            raise ValueError("Whole function CPG coverage is below 95%; inspect graph_coverage.json")
        retrievals, prompts = [], []
        for target,s in zip(targets,semantic):
            ranked = []
            tg = graph_for(target["code_sha256"])
            for candidate in s["semantic_candidates"]:
                demo = train_by_id[candidate["record_id"]]
                dg = graph_for(demo["code_sha256"])
                lexical = jaccard_tokens(target["code"], demo["code"])
                if self.cfg.variant == "paper":
                    syntax = sequence_similarity(tg["simsbt"], dg["simsbt"], substitution_cost=1) if tg["simsbt"] and dg["simsbt"] else 0.0
                else:
                    syntax = sequence_similarity(tg["ast_edge_tokens"], dg["ast_edge_tokens"], substitution_cost=2) if tg["ast_edge_tokens"] and dg["ast_edge_tokens"] else 0.0
                mixed = self.cfg.lexical_weight * lexical + (1-self.cfg.lexical_weight) * syntax
                ranked.append((mixed, demo, lexical, syntax))
            score,demo,lexical,syntax = sorted(ranked, key=lambda x:(-x[0],x[1]["record_id"]))[0]
            selected = {"record_id":demo["record_id"], "code_sha256":demo["code_sha256"], "code":demo["code"], "label":int(demo["sealed_label"])}
            retrievals.append({**s, "selected_demos":[selected], "mixed_score":score, "lexical_score":lexical, "syntactic_score":syntax})
            graph_context, graph_meta = raw_graph_context(tg, self.contract["prompt_context_policy"]["truncation_policy"])
            # One identical contract template for Code/Paper/Full. Identity and
            # domain are in the baseline instruction; no learned instruction.
            instruction = "You are now an excellent programmer. You are conducting a function vulnerability detection task for C/C++ language. Determine whether the target function contains a software vulnerability. Use the target code, graph context, and labeled reference example as evidence."
            policy = self.contract["prompt_context_policy"]["truncation_policy"] | {"context_limit":self.contract["prompt_context_policy"]["context_limit"]}
            prompt, truncation = fit_contracted_prompt(self.base,self.template_path.read_text(encoding="utf-8"),target["code"],graph_context,[selected],instruction,policy)
            prompts.append({"record_id":target["record_id"], "code_sha256":target["code_sha256"], "dataset":self.cfg.dataset, "split":self.cfg.split, "prompt":prompt, "prompt_sha256":digest(prompt), "selected_demo_ids":[demo["record_id"]], "selected_demo_code_sha256":[demo["code_sha256"]], "graph_view":"raw_whole_cpg_contract_cap", "graph_counts":graph_meta, "prompt_truncation":truncation})
        write_jsonl(self.output / "retrieval" / "retrievals.jsonl", retrievals)
        write_jsonl(self.output / "prompts" / "prompts.jsonl", prompts)
        config = asdict(self.cfg) | {"root":str(self.root)}
        graphs=graph_index  # Manifest fingerprints use summaries, not resident graphs.
        source_dir=original_source_dir(self.root)
        manifest = {"schema":SCHEMA, "status":"prepared_before_inference", "profile":self.cfg.variant, "config":config, "contract_sha256":file_hash(self.contract_path), "target_identity":identity(targets), "train_identity":identity(train), "candidate_identity":fingerprint([(r["record_id"],r["initial_candidate_ids"]) for r in candidates]), "vector_manifest":vector_meta, "prompt_template_sha256":file_hash(self.template_path), "pipeline_sha256":file_hash(Path(__file__)), "source_code_dir":str(source_dir) if source_dir else None, "source_hashes":{p.name:file_hash(p) for p in source_dir.glob("*.py")} if source_dir else {}, "graph_feature_identity":fingerprint(sorted((h,g["feature_sha256"]) for h,g in graphs.items())), "disabled_improvements":["C1_native_hybrid_ranker","C2","C3","C5","C6","C7","C8"], "retained_contract_controls":["shared_top50_candidate_pool","C4_metrics","fixed_model_dataset_context_and_output"], "adaptations":["common top50 before native semantic topK", f"CodeT5 encoder pooling: {vector_meta['pooling']}; original model weight revision unavailable", "code profile whitening refitted on train; source whitening artifacts absent", "one labeled training demonstration required by contract/paper", f"raw whole CPG {self.contract['prompt_context_policy']['truncation_policy']['graph_nodes_max']}/{self.contract['prompt_context_policy']['truncation_policy']['graph_edges_max']} instead of sliced GraphVerb", "shared contract template/model/output/context replace historical prompt/model"], "paper_underspecified_choices":{"semantic_top_k":self.cfg.semantic_top_k,"lexical_weight":self.cfg.lexical_weight,"tsne_dim":self.cfg.tsne_dim,"tsne_perplexity":self.cfg.tsne_perplexity,"tsne_iterations":self.cfg.tsne_iterations,"tsne_is_transductive_on_code_only":self.cfg.variant=="paper"}, "reuse_audit":audit}
        import importlib.metadata
        versions={}
        for package in ("numpy","torch","transformers","scikit-learn","pyarrow","PyYAML","google-genai"):
            try: versions[package]=importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError: versions[package]=None
        revision=subprocess.run(["git","-C",str(self.grad),"rev-parse","HEAD"],capture_output=True,text=True)
        manifest["commit"]=revision.stdout.strip() if revision.returncode==0 else None
        manifest["contract_revision"]=self.contract.get("contract_revision",self.contract["contract_version"])
        manifest["runtime"]={"python":sys.version,"packages":versions,"joern_jvm_heap_max":"2g","joern_jvm_active_processors":4}
        manifest["graph_coverage"]=graph_coverage
        manifest["existing_full_comparison_ready"]=audit["existing_full_prompt_audit"]["comparison_ready"]
        manifest["prompt_context_limit_implementation"]="Full prefix fitter plus conservative UTF-8 byte bound for non-ASCII inputs; node/edge caps applied before rendering; not a measured token count"
        manifest["paper_sha256"]=local_paper_hash(self.root)
        manifest["paper_source_status"]="local_pdf_found" if manifest["paper_sha256"] else "local_pdf_absent"
        write_json(self.output / "run_manifest.json", manifest)
        return manifest

    @exclusive_stage
    def freeze(self) -> dict:
        manifest_path = self.output / "run_manifest.json"
        if not manifest_path.is_file():
            raise RuntimeError("Prepare before freeze")
        files = [manifest_path, self.output/"prompts"/"prompts.jsonl", self.output/"retrieval"/"common_candidates.jsonl", self.output/"retrieval"/"retrievals.jsonl", self.contract_path, self.template_path, Path(__file__), self.manifest_path, self.paths["targets"], self.paths["labels"], Path(self.base.__file__), Path(self.canonical.__file__)]
        frozen = {"schema":SCHEMA, "files":{str(p.relative_to(self.root)):file_hash(p) for p in files}, "config":asdict(self.cfg)|{"root":str(self.root)}}
        write_json(self.output/"freeze.json",frozen)
        return frozen

    @exclusive_stage
    def infer(self) -> dict:
        frozen = json.loads((self.output/"freeze.json").read_text(encoding="utf-8"))
        for name,expected in frozen["files"].items():
            if file_hash(self.root/name) != expected:
                raise ValueError(f"Frozen input changed: {name}")
        if frozen["config"] != asdict(self.cfg)|{"root":str(self.root)}:
            raise ValueError("Config differs from frozen preparation")
        settings = load_fpt_settings()
        if settings is not None:
            genai, types = fpt_sdk(settings)
            project, location = None, None
        else:
            from google import genai
            from google.genai import types
            project,location = os.environ.get("VERTEX_PROJECT"),os.environ.get("VERTEX_LOCATION")
            if not project or not location:
                raise RuntimeError("Set VERTEX_PROJECT and VERTEX_LOCATION")
        inf = self.contract["inference_config"]
        identity = fpt_identity(settings) if settings is not None else self.contract["backbone_llm"]
        model = identity["model"]
        signature = fingerprint({**identity,"inference":inf})
        prompts = read_jsonl(self.output/"prompts"/"prompts.jsonl")
        checkpoint = self.output/"inference"/"raw_responses.checkpoint.jsonl"
        prior = {r["record_id"]:r for r in read_response_checkpoint(checkpoint)}
        attempts = re.search(r"max_attempts=(\d+)",inf["retry_policy"])
        delay = re.search(r"exponential_backoff=(\d+)s\.\.(\d+)s",inf["retry_policy"])
        if not attempts or not delay:
            raise ValueError("Unsupported retry policy")
        responses = {}
        for p in prompts:
            old = prior.get(p["record_id"])
            if old and old.get("request_status")=="ok" and old.get("prompt_sha256")==p["prompt_sha256"] and old.get("inference_fingerprint")==signature:
                responses[p["record_id"]] = old
        remaining = iter(p for p in prompts if p["record_id"] not in responses)
        worker_count = min(self.cfg.inference_workers, len(prompts)-len(responses))
        print(f"inference: {len(responses)}/{len(prompts)} cached; {worker_count} {identity['provider']} workers",flush=True)
        local = threading.local()
        clients, clients_lock = [], threading.Lock()

        def request(p):
            # Reuse one HTTP client per worker without sharing mutable clients.
            client = getattr(local,"client",None)
            if client is None:
                client = genai.Client(vertexai=True,project=project,location=location)
                local.client = client
                with clients_lock:
                    clients.append(client)
            generation = types.GenerateContentConfig(temperature=inf["temperature"],seed=inf["seed"],max_output_tokens=inf["max_tokens"])
            raw,error = "",None
            for attempt in range(1,int(attempts[1])+1):
                try:
                    raw = client.models.generate_content(model=model,contents=p["prompt"],config=generation).text or ""
                    error = None
                    break
                except Exception as exc:
                    error = repr(exc)
                    if attempt < int(attempts[1]):
                        time.sleep(min(int(delay[2]),int(delay[1])*2**(attempt-1)))
            return {**p,"raw_response":raw,"request_error":error,"request_status":"ok" if error is None else "invalid_exhausted","attempts":attempt,"inference_fingerprint":signature,"model":model}

        checkpoint.parent.mkdir(parents=True,exist_ok=True)
        try:
            if worker_count:
                with ThreadPoolExecutor(max_workers=worker_count) as pool, checkpoint.open("a",encoding="utf-8",newline="\n") as handle:
                    # Keep at most one outstanding request per worker. Only the
                    # coordinator writes durable checkpoints as results arrive.
                    pending = {}
                    for _ in range(worker_count):
                        prompt = next(remaining)
                        pending[pool.submit(request,prompt)] = prompt["record_id"]
                    while pending:
                        done,_ = wait(pending,return_when=FIRST_COMPLETED)
                        for future in done:
                            record_id = pending.pop(future)
                            response = future.result()
                            handle.write(json.dumps(response,ensure_ascii=False,sort_keys=True)+"\n")
                            handle.flush()
                            os.fsync(handle.fileno())
                            responses[record_id] = response
                            completed = len(responses)
                            if completed%25==0 or completed==len(prompts):
                                print(f"inference: {completed}/{len(prompts)}",flush=True)
                            prompt = next(remaining,None)
                            if prompt is not None:
                                pending[pool.submit(request,prompt)] = prompt["record_id"]
        finally:
            for client in clients:
                client.close()
        response_path = self.output/"inference"/"raw_responses.jsonl"
        write_jsonl(response_path,[responses[p["record_id"]] for p in prompts])
        metrics = self.base.evaluate(response_path,self.paths["labels"],self.output/"evaluation")
        request_errors=sum(response.get("request_status")!="ok" for response in responses.values())
        write_json(self.output/"completion.json",{"status":"complete","evaluation":metrics,"request_error_count":request_errors,"freeze_sha256":file_hash(self.output/"freeze.json")})
        return metrics


def run_tool(tool: Path, args: list[str]) -> None:
    if os.name == "nt":
        def wsl_path(value):
            if re.match(r"^[A-Za-z]:[/\\]", value):
                return "/mnt/"+value[0].lower()+"/"+value[3:].replace("\\","/")
            return value
        command = ["wsl.exe","--exec",str(tool).replace("\\","/"),"-J-Xms128m","-J-Xmx2g","-J-XX:ActiveProcessorCount=4",*[wsl_path(a) for a in args]]
    else:
        command = [str(tool),"-J-Xms128m","-J-Xmx2g","-J-XX:ActiveProcessorCount=4",*args]
    result = subprocess.run(command,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=240)
    if result.returncode:
        raise RuntimeError(f"Joern failed ({result.returncode}): {(result.stderr+result.stdout)[-3000:]}")


def fit_contracted_prompt(base,template,target,graph,demos,instruction,policy):
    """Keep Full's prefix policy, including a safe bound for UTF-8 BPE text.

    The shared Full fitter interprets context_limit as characters. ASCII chars
    are a conservative token bound; for Unicode use UTF-8 bytes instead of
    silently allowing extra bytes/tokens. Record both units explicitly.
    """
    effective=dict(policy)
    cap=int(policy["context_limit"])
    while True:
        prompt,metadata=base.fit_prompt(template,target,graph,demos,instruction,effective)
        encoded=len(prompt.encode("utf-8"))
        if encoded<=cap:
            metadata.update(context_limit=cap,effective_character_budget=effective["context_limit"],prompt_utf8_bytes=encoded,token_count_measured=False)
            return prompt,metadata
        effective["context_limit"]-=max(1,encoded-cap)
        if effective["context_limit"]<1:
            raise ValueError("Contract prompt instructions exceed context budget")


def parse_graphml(path: Path) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    ns = {"g":"http://graphml.graphdrawing.org/xmlns"}
    keys = {k.attrib["id"]:k.attrib.get("attr.name",k.attrib["id"]) for k in root.findall("g:key",ns)}
    def properties(element):
        return {keys[d.attrib["key"]]:d.text or "" for d in element.findall("g:data",ns)}
    nodes=[]
    for node in root.findall(".//g:node",ns):
        props=properties(node)
        kind=props.get("labelV",props.get("_label",props.get("label","")))
        nodes.append({"id":node.attrib["id"],"type":kind,"code":props.get("CODE",props.get("code","")),"name":props.get("NAME",props.get("name","")),"external":props.get("IS_EXTERNAL",props.get("isExternal","false")).lower()=="true","order":int(props.get("ORDER",props.get("order","0")) or 0)})
    edges=[]
    for edge in root.findall(".//g:edge",ns):
        props=properties(edge)
        edges.append({"src":edge.attrib["source"],"dst":edge.attrib["target"],"label":props.get("labelE",props.get("_label",props.get("label","")))})
    if not nodes or not any(n["type"] for n in nodes):
        raise ValueError("Whole CPG GraphML has no typed nodes")
    by_id={n["id"]:n for n in nodes}
    ast_edges=[e for e in edges if e["label"]=="AST"]
    children={}
    parented=set()
    for edge in ast_edges:
        if edge["src"] not in by_id or edge["dst"] not in by_id:
            raise ValueError("Dangling AST edge")
        children.setdefault(edge["src"],[]).append(edge["dst"])
        parented.add(edge["dst"])
    roots=[n["id"] for n in nodes if n["type"]=="METHOD" and not n["external"] and n["name"]!="<global>" and n["id"] in children]
    # Whole source-function CPG: remove external method stubs/global metadata,
    # not source statements. This is ownership filtering, not a sink slice.
    owned=set()
    def ownership(nid):
        if nid in owned:
            return
        owned.add(nid)
        for child in children.get(nid,[]):
            ownership(child)
    for nid in roots:
        ownership(nid)
    full_node_count,full_edge_count=len(nodes),len(edges)
    nodes=[n for n in nodes if n["id"] in owned]
    edges=[e for e in edges if e["src"] in owned and e["dst"] in owned]
    ast_edges=[e for e in edges if e["label"]=="AST"]
    tokens=[]
    active=set()
    def visit(nid):
        if nid in active:
            raise ValueError("AST cycle")
        active.add(nid)
        kind=by_id[nid]["type"]
        # Sim_SBT uses simplified PREORDER, unlike SBT's repeated type labels
        # and parentheses (ComFormer §III-A.2, Fig. 2; cited by GRACE).
        tokens.append(kind)
        for child in sorted(children.get(nid,[]),key=lambda x:(by_id[x]["order"],x)):
            visit(child)
        active.remove(nid)
    for nid in sorted(roots):
        visit(nid)
    # This reproduces genexample.py's sequence primitive on AST edge text;
    # upstream train_ast_clean.csv and its serializer are not shipped.
    edge_tokens=" ".join(f"{e['src']}->{e['dst']}[{e['label']}]" for e in ast_edges).split()
    return {"nodes":nodes,"edges":edges,"simsbt":tokens,"ast_edge_tokens":edge_tokens,"edge_types":dict(Counter(e["label"] for e in edges)),"simsbt_method":"ordered_joern_ast_type_preorder_v2","graph_status":"joern_exported" if nodes and edges else "joern_no_function_ast","exported_node_count":full_node_count,"exported_edge_count":full_edge_count}


def sequence_similarity(a: list[str], b: list[str], substitution_cost: int) -> float:
    if not a and not b:
        return 1.0
    try:
        from rapidfuzz.distance import Levenshtein
        distance=Levenshtein.distance(a,b,weights=(1,1,substitution_cost))
    except ImportError:
        previous=list(range(len(b)+1))
        for i,left in enumerate(a,1):
            current=[i]
            for j,right in enumerate(b,1):
                current.append(min(current[-1]+1,previous[j]+1,previous[j-1]+(0 if left==right else substitution_cost)))
            previous=current
        distance=previous[-1]
    return (len(a)+len(b)-distance)/(len(a)+len(b))


def jaccard_tokens(a: str,b: str) -> float:
    left,right=set(a.split()),set(b.split())
    return len(left&right)/len(left|right) if left|right else 1.0


def merge_joern_shard_archives(archive_paths: list[Path], root: Path = ROOT) -> dict:
    """Validate and merge one complete set of portable Joern shard archives."""
    if not archive_paths:
        raise ValueError("Provide every archive from one joern-shard-count run")
    bundles = []
    for archive_path in archive_paths:
        with zipfile.ZipFile(archive_path) as bundle:
            try:
                manifest = json.loads(bundle.read("joern_shard_manifest.json"))
            except (KeyError, json.JSONDecodeError) as exc:
                raise ValueError(f"Invalid shard archive manifest: {archive_path}") from exc
            if manifest.get("schema") != "joern-shard-v1":
                raise ValueError(f"Unsupported Joern shard archive: {archive_path}")
            bundles.append((archive_path, manifest))
    first = bundles[0][1]
    count = first["shard_count"]
    if len(bundles) != count:
        raise ValueError(f"Expected all {count} shard archives, received {len(bundles)}")
    if any(m.get("job_identity") != first.get("job_identity") or m.get("shard_count") != count
           for _, m in bundles):
        raise ValueError("Shard archives do not belong to the same dataset/profile/contract job")
    indexes = [m["shard_index"] for _, m in bundles]
    if sorted(indexes) != list(range(count)):
        raise ValueError("Shard archive indexes must cover each index exactly once")
    required = first["required_code_hashes"]
    if required != sorted(set(required)) or fingerprint(required) != first["required_code_hashes_sha256"]:
        raise ValueError("Shard manifest required-code identity is corrupt")
    assigned_all = []
    for _, manifest in bundles:
        assigned = manifest["assigned_code_hashes"]
        if assigned != sorted(set(assigned)):
            raise ValueError("Shard manifest contains duplicate or unsorted code hashes")
        if any(int(h[:16], 16) % count != manifest["shard_index"] for h in assigned):
            raise ValueError("A code hash is assigned to the wrong shard")
        if [f["code_sha256"] for f in manifest["features"]] != assigned:
            raise ValueError("Shard feature index does not match its assigned hashes")
        assigned_all.extend(assigned)
    if sorted(assigned_all) != required or len(set(assigned_all)) != len(assigned_all):
        raise ValueError("Shards have missing, duplicated, or unexpected code hashes")

    cache = root.resolve() / "Graduation-Project" / "Ablation_V2" / "Reproduced-Code-Based" / "shared_cache" / "joern"
    cache.mkdir(parents=True, exist_ok=True)
    merged = reused = 0
    with tempfile.TemporaryDirectory(prefix="joern-shard-merge-", dir=cache) as temp_name:
        staging = Path(temp_name)
        for archive_path, manifest in bundles:
            with zipfile.ZipFile(archive_path) as bundle:
                names = set(bundle.namelist())
                expected_names = {"joern_shard_manifest.json"}
                for code_hash in manifest["assigned_code_hashes"]:
                    expected_names.update(f"joern/{code_hash}/{name}" for name in
                                          ("features.json.gz", "target.bin.gz", "target.c"))
                if names != expected_names:
                    raise ValueError(f"Unexpected or missing files in Joern shard archive: {archive_path}")
                for code_hash in manifest["assigned_code_hashes"]:
                    stage_card = staging / code_hash
                    stage_card.mkdir()
                    for name in ("features.json.gz", "target.bin.gz", "target.c"):
                        (stage_card / name).write_bytes(bundle.read(f"joern/{code_hash}/{name}"))
                    if digest((stage_card / "target.c").read_bytes()) != code_hash:
                        raise ValueError(f"Source code hash mismatch in shard {manifest['shard_index']}: {code_hash}")
                    feature = read_graph_feature(stage_card / "features.json.gz")
                    feature_sha = feature.pop("feature_sha256", None)
                    if feature.get("schema") != "joern_whole_graph_v3" or feature.get("code_sha256") != code_hash or feature_sha != fingerprint(feature):
                        raise ValueError(f"Joern feature fingerprint mismatch for {code_hash}")
                    binary = stage_card / "target.bin.gz"
                    if (file_hash(binary) != feature.get("source_cpg_sha256") or
                            cpg_content_hash(binary) != feature.get("source_cpg_uncompressed_sha256")):
                        raise ValueError(f"Joern CPG checksum mismatch for {code_hash}")
                    destination = cache / code_hash
                    if destination.exists():
                        current_path = destination / "features.json.gz"
                        if not current_path.is_file():
                            raise ValueError(f"Existing Joern cache card is incomplete: {destination}")
                        current = read_graph_feature(current_path)
                        current_sha = current.pop("feature_sha256", None)
                        current_binary = local_path(current.get("source_cpg", ""), root)
                        if (current.get("schema") != "joern_whole_graph_v3" or current.get("code_sha256") != code_hash or
                                current_sha != fingerprint(current) or not current_binary.is_file() or
                                file_hash(current_binary) != current.get("source_cpg_sha256")):
                            raise ValueError(f"Existing Joern cache card failed validation: {destination}")
                        reused += 1
                    else:
                        os.replace(stage_card, destination)
                        merged += 1
    return {"status": "merged", "dataset": first["dataset"], "split": first["split"],
            "variant": first["variant"], "job_identity": first["job_identity"],
            "shards": count, "required_code_records": len(required),
            "new_cards": merged, "existing_cards_reused": reused, "cache": str(cache)}


def raw_graph_context(graph: dict,policy: dict) -> tuple[str,dict]:
    nodes=graph["nodes"][:int(policy["graph_nodes_max"])]
    if graph.get("schema") == "joern_legacy_text_v1":
        edges=graph["edges"][:int(policy["graph_edges_max"])]
        if not nodes or not graph["edges"]:
            return "GRAPH UNAVAILABLE: legacy Joern cache did not preserve both node and edge records.",{"nodes":0,"edges":0,"source_nodes":len(graph["nodes"]),"source_edges":len(graph["edges"]),"legacy_cache":True}
        node_lines=[]
        for i,n in enumerate(nodes):
            line=f"AST {i+1} | {n['type']}"
            if n.get("code"):
                line += " | " + n["code"]
            node_lines.append(line)
        text=("LEGACY JOERN GRAPH PREFIX (node IDs and node-to-edge mapping were not retained by the source cache):\n"
              + "\n".join(node_lines))
        text+="\nEDGES (original Joern endpoint IDs):\n"+"\n".join(f"{e['src']} -> {e['dst']} [{e['label']}]" for e in edges)
        return text,{"nodes":len(nodes),"edges":len(edges),"source_nodes":len(graph["nodes"]),"source_edges":len(graph["edges"]),"legacy_cache":True,"node_ids_available":False}
    selected={n["id"] for n in nodes}
    edges=[e for e in graph["edges"] if e["src"] in selected and e["dst"] in selected][:int(policy["graph_edges_max"])]
    if not graph["nodes"] or not graph["edges"]:
        return "GRAPH UNAVAILABLE: Joern could not extract a function AST/CPG from this exact snippet.",{"nodes":0,"edges":0,"source_nodes":len(graph["nodes"]),"source_edges":len(graph["edges"])}
    text="NODES (whole function CPG prefix; no sink selection):\n"+"\n".join(f"{n['id']} | {n['type']} | {n['code']}" for n in nodes)
    text+="\nEDGES:\n"+"\n".join(f"{e['src']} -> {e['dst']} [{e['label']}]" for e in edges)
    return text,{"nodes":len(nodes),"edges":len(edges),"source_nodes":len(graph["nodes"]),"source_edges":len(graph["edges"])}


def main(variant: str | None = None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=("audit","export-cpgs","prepare","rebuild-full-retrievals","merge-joern-shards","freeze","infer"))
    p.add_argument("--variant",choices=("code","paper"),default=variant or "code")
    p.add_argument("--dataset",choices=("devign","reveal"),default="devign")
    p.add_argument("--split",choices=("validation","test"),default="validation")
    p.add_argument("--model-dir")
    p.add_argument("--max-targets",type=int)
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--inference-workers",type=int,default=10)
    p.add_argument("--joern-shard-index",type=int,default=0)
    p.add_argument("--joern-shard-count",type=int,default=1)
    p.add_argument("--joern-shard-archives",nargs="*")
    args=p.parse_args()
    if args.stage == "merge-joern-shards":
        archives = [Path(value) for value in (args.joern_shard_archives or [])]
        print(json.dumps(merge_joern_shard_archives(archives),ensure_ascii=False,indent=2,default=str))
        return
    pipeline=Pipeline(Config(variant=args.variant,dataset=args.dataset,split=args.split,model_dir=args.model_dir,max_targets=args.max_targets,workers=args.workers,inference_workers=args.inference_workers,joern_shard_index=args.joern_shard_index,joern_shard_count=args.joern_shard_count))
    print(json.dumps(getattr(pipeline,args.stage.replace("-","_"))(),ensure_ascii=False,indent=2,default=str))


if __name__=="__main__":
    main()
