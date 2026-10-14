from __future__ import annotations

import gc
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time
from contextlib import contextmanager
from dataclasses import asdict
from itertools import zip_longest
from pathlib import Path
from typing import Any

import numpy as np

BGE_MODEL = "BAAI/bge-code-v1"
BGE_REVISION = "bd67852057c5d7ddcc7b8234d9d6c410117ed851"
CODET5_MODEL = "Salesforce/codet5-base"
MAX_LENGTH = 512
CANDIDATE_K = 50
ROOT = Path(__file__).resolve().parents[2]
V3_ROOT = ROOT / "Graduation-Project" / "Ablation_V3"
CACHE_ROOT = V3_ROOT / "shared_cache"
RUNTIME_ROOT = V3_ROOT / "runtime"

MODEL_SPECS = {
    "bge_code_v1": {
        "model_id": BGE_MODEL,
        "revision": BGE_REVISION,
        "pooling": "last_token_l2_normalized",
        "precision": "float16_cuda_float32_cpu",
    },
    "codet5_base": {
        "model_id": CODET5_MODEL,
        "revision": "local_snapshot_or_huggingface_resolved_revision",
        "pooling": "masked_mean_l2_normalized",
        "precision": "float32",
    },
}


def _digest(data: bytes | str) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def _fingerprint(value: Any) -> str:
    return _digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def _file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@contextmanager
def _file_lock(path: Path, description: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    print(f"Waiting for shared Ablation_V3 resource lock: {description}", flush=True)
    try:
        if os.name == "nt":
            import msvcrt
            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(2)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        print(f"Acquired shared Ablation_V3 resource lock: {description}", flush=True)
        yield
    finally:
        try:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.{time.time_ns()}.partial")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


def _row_identity(rows: list[dict[str, Any]]) -> str:
    return _fingerprint([(row["record_id"], row["code_sha256"]) for row in rows])


def _model_module(root: Path, dataset: str):
    module_path = root / "Graduation-Project" / "Ablation_V2" / dataset.capitalize() / "Ablations" / "Full-cai-tien" / "full_cai_tien_pipeline.py"
    name = f"ablation_v3_full_{dataset}_{os.getpid()}_{time.time_ns()}"
    spec = importlib.util.spec_from_file_location(name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load Full-cai-tien pipeline at {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _single_addition_module(root: Path, dataset: str):
    module_path = root / "Graduation-Project" / "Ablation_V2" / dataset.capitalize() / "Ablations" / "single_addition_runner.py"
    name = f"ablation_v3_single_{dataset}_{os.getpid()}_{time.time_ns()}"
    spec = importlib.util.spec_from_file_location(name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load single-addition prompt helpers at {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _codet5_path() -> Path:
    configured = os.environ.get("CODET5_MODEL_DIR")
    if configured:
        path = Path(configured).expanduser().resolve()
        if path.is_dir():
            return path
        raise FileNotFoundError(f"CODET5_MODEL_DIR does not exist: {path}")
    hub = Path.home() / ".cache" / "huggingface" / "hub" / "models--Salesforce--codet5-base"
    ref = hub / "refs" / "main"
    if ref.is_file():
        commit = ref.read_text(encoding="utf-8").strip()
        candidate = hub / "snapshots" / commit
        if candidate.is_dir():
            return candidate
    legacy = ROOT / "GRACE-original-code" / "model" / "codet5-base"
    if legacy.is_dir() and any(legacy.glob("*.safetensors")) or legacy.is_dir() and any(legacy.glob("*.bin")):
        return legacy.resolve()
    try:
        from huggingface_hub import snapshot_download
        revision = os.environ.get("CODET5_REVISION")
        resolved = snapshot_download(repo_id=CODET5_MODEL, revision=revision)
        return Path(resolved).resolve()
    except Exception as exc:
        raise FileNotFoundError(
            "CodeT5 checkpoint is not cached. Set CODET5_MODEL_DIR or allow the first Hugging Face download."
        ) from exc


def _codet5_identity(model_path: Path) -> dict[str, Any]:
    files = sorted(
        p for p in model_path.iterdir()
        if p.is_file() and p.suffix in {".bin", ".safetensors", ".json", ".model", ".txt"}
    )
    if not files:
        raise FileNotFoundError(f"No CodeT5 checkpoint files found in {model_path}")
    signature = [{"name": p.name, "size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns} for p in files]
    identity_cache = CACHE_ROOT / "model_identity" / f"codet5_{_fingerprint(signature)}.json"
    if identity_cache.is_file():
        cached = json.loads(identity_cache.read_text(encoding="utf-8"))
        if cached.get("signature") == signature:
            return {"path_name": model_path.name, "files": cached["files"], "resolved_path": str(model_path)}
    hashes = [{"name": p.name, "size": p.stat().st_size, "sha256": _file_hash(p)} for p in files]
    _write_json_atomic(identity_cache, {"signature": signature, "files": hashes})
    return {"path_name": model_path.name, "files": hashes, "resolved_path": str(model_path)}


def _encoder_spec(dataset: str, role: str, rows: list[dict[str, Any]], model_key: str, model_identity: Any) -> dict[str, Any]:
    return {
        "schema": "ablation_v3_embeddings_v1",
        "dataset": dataset,
        "role": role,
        "rows_identity": _row_identity(rows),
        "model_key": model_key,
        "model_spec": MODEL_SPECS[model_key],
        "model_identity": model_identity,
        "max_length": MAX_LENGTH,
        "seed": 42,
    }


def _cache_paths(dataset: str, model_key: str, spec: dict[str, Any]) -> tuple[Path, Path]:
    stem = _fingerprint(spec)
    base = CACHE_ROOT / "embeddings" / dataset / model_key / stem
    return base.with_suffix(".npy"), base.with_suffix(".json")


def _read_valid_cache(dataset: str, model_key: str, spec: dict[str, Any], rows: list[dict[str, Any]]):
    vector_path, manifest_path = _cache_paths(dataset, model_key, spec)
    if not vector_path.is_file() or not manifest_path.is_file():
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    vectors = np.load(vector_path, mmap_mode="r", allow_pickle=False)
    if manifest.get("spec") != spec or manifest.get("sha256") != _file_hash(vector_path):
        raise ValueError(f"Embedding cache manifest/hash mismatch: {vector_path}")
    if manifest.get("shape") != list(vectors.shape) or vectors.shape[0] != len(rows) or not np.isfinite(vectors).all():
        raise ValueError(f"Invalid embedding cache shape/data: {vector_path}")
    if manifest.get("row_keys_sha256") != _row_identity(rows):
        raise ValueError(f"Embedding cache row identity mismatch: {vector_path}")
    return vectors, manifest


def _select_device(torch, model_key: str):
    if torch.cuda.is_available():
        free_bytes, total_bytes = torch.cuda.mem_get_info(0)
        minimum = (8 if model_key == "bge_code_v1" else 3) * 1024**3
        if free_bytes >= minimum:
            return torch.device("cuda:0"), torch.float16 if model_key == "bge_code_v1" else torch.float32, {
                "name": torch.cuda.get_device_name(0),
                "free_bytes_before_load": int(free_bytes),
                "total_bytes": int(total_bytes),
            }
    try:
        import psutil
        available = int(psutil.virtual_memory().available)
    except ImportError:
        available = 0
    minimum_ram = (12 if model_key == "bge_code_v1" else 5) * 1024**3
    if available >= minimum_ram:
        return torch.device("cpu"), torch.float32, {"available_ram_bytes_before_load": available}
    raise MemoryError(
        f"Insufficient free memory to load {model_key} safely. The runner checked GPU/host memory before model load. "
        "Free resources or increase available RAM/VRAM; it will not risk an allocator OOM."
    )


def _load_encoder(model_key: str, model_identity: Any):
    import torch
    torch.manual_seed(42)
    device, dtype, memory_info = _select_device(torch, model_key)
    if model_key == "bge_code_v1":
        from transformers import AutoModel, AutoTokenizer
        tokenizer = AutoTokenizer.from_pretrained(
            BGE_MODEL, revision=BGE_REVISION, trust_remote_code=True, local_files_only=False
        )
        tokenizer.padding_side = "right"
        model = AutoModel.from_pretrained(
            BGE_MODEL, revision=BGE_REVISION, trust_remote_code=True, torch_dtype=dtype,
            low_cpu_mem_usage=True, local_files_only=False
        ).eval().to(device)
        return tokenizer, model, device, dtype, memory_info, model_identity
    if model_key == "codet5_base":
        from transformers import AutoModelForSeq2SeqLM, RobertaTokenizer
        model_path = Path(model_identity["resolved_path"])
        import inspect
        args = inspect.signature(RobertaTokenizer.__init__).parameters
        if "vocab" in args:
            tokenizer = RobertaTokenizer(vocab=str(model_path / "vocab.json"), merges=str(model_path / "merges.txt"))
        else:
            tokenizer = RobertaTokenizer(vocab_file=str(model_path / "vocab.json"), merges_file=str(model_path / "merges.txt"))
        model, loading = AutoModelForSeq2SeqLM.from_pretrained(
            model_path, local_files_only=True, output_loading_info=True, torch_dtype=dtype
        )
        if model.config.model_type != "t5" or any(k.startswith(("encoder.", "shared.")) for k in loading.get("missing_keys", [])):
            raise ValueError("Checkpoint does not fully initialize a real CodeT5 encoder.")
        encoder = model.get_encoder().eval().to(device)
        del model
        gc.collect()
        return tokenizer, encoder, device, dtype, memory_info, model_identity
    raise ValueError(f"Unknown embedding model: {model_key}")


def _pool_bge(last_hidden, attention_mask, torch):
    lengths = attention_mask.sum(dim=1) - 1
    batch = torch.arange(last_hidden.shape[0], device=last_hidden.device)
    return last_hidden[batch, lengths]


def _embed_rows(model_key: str, rows: list[dict[str, Any]], tokenizer, model, device, batch_size: int) -> np.ndarray:
    import torch
    vector_path = None
    hidden_size = int(getattr(model.config, "hidden_size", 768))
    if model_key == "codet5_base":
        hidden_size = int(model.config.d_model)
    temp_path = CACHE_ROOT / "embeddings" / "_partial" / f"{model_key}_{os.getpid()}_{time.time_ns()}.npy"
    temp_path.parent.mkdir(parents=True, exist_ok=True)
    matrix = np.lib.format.open_memmap(temp_path, mode="w+", dtype="float16", shape=(len(rows), hidden_size))
    try:
        with torch.inference_mode():
            for start in range(0, len(rows), batch_size):
                batch = rows[start:start + batch_size]
                encoded = tokenizer(
                    [str(row["code"]) for row in batch], max_length=MAX_LENGTH, padding=True,
                    truncation=True, return_tensors="pt", pad_to_multiple_of=8
                )
                encoded = {key: value.to(device) for key, value in encoded.items()}
                output = model(**encoded)
                if model_key == "bge_code_v1":
                    vector = _pool_bge(output.last_hidden_state, encoded["attention_mask"], torch)
                else:
                    mask = encoded["attention_mask"].unsqueeze(-1).to(output.last_hidden_state.dtype)
                    vector = (output.last_hidden_state * mask).sum(1) / mask.sum(1).clamp(min=1)
                vector = torch.nn.functional.normalize(vector.float(), p=2, dim=1)
                matrix[start:start + len(batch)] = vector.cpu().numpy().astype("float16", copy=False)
                del encoded, output, vector
                if start == 0 or start % (batch_size * 500) == 0:
                    print(f"{model_key} embeddings: {min(start + batch_size, len(rows))}/{len(rows)}", flush=True)
        matrix.flush()
        del matrix
        loaded = np.load(temp_path, mmap_mode="r", allow_pickle=False)
        return np.asarray(loaded).copy()
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _make_role_cache(dataset: str, model_key: str, role: str, rows: list[dict[str, Any]], spec: dict[str, Any], vectors: np.ndarray, model_meta: dict[str, Any]):
    vector_path, manifest_path = _cache_paths(dataset, model_key, spec)
    vector_path.parent.mkdir(parents=True, exist_ok=True)
    temp_vector = vector_path.with_suffix(".partial.npy")
    temp_manifest = manifest_path.with_suffix(".partial.json")
    matrix = np.lib.format.open_memmap(temp_vector, mode="w+", dtype="float16", shape=vectors.shape)
    try:
        for start in range(0, vectors.shape[0], 1024):
            matrix[start:start + 1024] = vectors[start:start + 1024]
        matrix.flush()
    finally:
        del matrix
    temp_vector.replace(vector_path)
    manifest = {
        "spec": spec,
        "shape": list(vectors.shape),
        "dtype": "float16_normalized",
        "sha256": _file_hash(vector_path),
        "row_keys_sha256": _row_identity(rows),
        "model": model_meta,
        "role": role,
    }
    temp_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp_manifest.replace(manifest_path)
    return np.load(vector_path, mmap_mode="r", allow_pickle=False), manifest


def _ensure_embeddings(dataset: str, model_key: str, train: list[dict[str, Any]], targets: list[dict[str, Any]]):
    if model_key == "bge_code_v1":
        model_identity = {"model_id": BGE_MODEL, "revision": BGE_REVISION}
    else:
        model_path = _codet5_path()
        model_identity = _codet5_identity(model_path) | {"resolved_path": str(model_path)}
    roles = [("train", train), ("targets", targets)]
    specs = {role: _encoder_spec(dataset, role, rows, model_key, model_identity) for role, rows in roles}
    existing = {role: _read_valid_cache(dataset, model_key, specs[role], rows) for role, rows in roles}
    if all(value is not None for value in existing.values()):
        return existing["train"][0], existing["targets"][0], {
            "train": existing["train"][1], "targets": existing["targets"][1],
            "cache_reused": True, "model_key": model_key,
        }
    with _file_lock(RUNTIME_ROOT / "embedding_model.lock", "single local embedding model"):
        existing = {role: _read_valid_cache(dataset, model_key, specs[role], rows) for role, rows in roles}
        if all(value is not None for value in existing.values()):
            return existing["train"][0], existing["targets"][0], {
                "train": existing["train"][1], "targets": existing["targets"][1],
                "cache_reused": True, "model_key": model_key,
            }
        tokenizer, model, device, dtype, memory_info, _ = _load_encoder(model_key, model_identity)
        metadata = {
            "model_id": MODEL_SPECS[model_key]["model_id"],
            "revision": MODEL_SPECS[model_key]["revision"],
            "device": str(device),
            "dtype": str(dtype),
            "memory_info": memory_info,
            "max_length": MAX_LENGTH,
            "pooling": MODEL_SPECS[model_key]["pooling"],
        }
        batch_size = 1
        try:
            for role, rows in roles:
                if existing[role] is not None:
                    continue
                vectors = _embed_rows(model_key, rows, tokenizer, model, device, batch_size)
                existing[role] = _make_role_cache(dataset, model_key, role, rows, specs[role], vectors, metadata)
                del vectors
                gc.collect()
            del model, tokenizer
            gc.collect()
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
        except Exception:
            del model, tokenizer
            gc.collect()
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
            raise
    return existing["train"][0], existing["targets"][0], {
        "train": existing["train"][1], "targets": existing["targets"][1],
        "cache_reused": False, "model_key": model_key,
    }


def _ensure_rankings(dataset: str, model_key: str, train: list[dict[str, Any]], targets: list[dict[str, Any]], train_vecs, target_vecs, embedding_meta):
    spec = {
        "schema": "ablation_v3_topk_v2", "dataset": dataset, "model_key": model_key,
        "train_identity": _row_identity(train), "target_identity": _row_identity(targets),
        "train_embedding_sha256": embedding_meta["train"]["sha256"],
        "target_embedding_sha256": embedding_meta["targets"]["sha256"],
        "k": min(CANDIDATE_K, len(train)), "similarity": "cosine_dot_unit_normalized",
        "class_rankings": True,
    }
    base = CACHE_ROOT / "rankings" / dataset / model_key / _fingerprint(spec)
    index_path = base.with_suffix(".indices.npy")
    score_path = base.with_suffix(".scores.npy")
    manifest_path = base.with_suffix(".json")

    def load():
        if not index_path.is_file() or not score_path.is_file() or not manifest_path.is_file():
            return None
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        indices = np.load(index_path, mmap_mode="r", allow_pickle=False)
        scores = np.load(score_path, mmap_mode="r", allow_pickle=False)
        if manifest.get("spec") != spec or manifest.get("indices_sha256") != _file_hash(index_path) or manifest.get("scores_sha256") != _file_hash(score_path):
            raise ValueError(f"Semantic ranking cache manifest/hash mismatch: {base}")
        if indices.shape != scores.shape or indices.shape != (len(targets), 3, min(CANDIDATE_K, len(train))):
            raise ValueError(f"Invalid semantic ranking cache shape: {base}")
        return indices, scores, manifest

    cached = load()
    if cached is not None:
        return cached
    with _file_lock(RUNTIME_ROOT / "ranking_cache.lock", "CPU semantic index build"):
        cached = load()
        if cached is not None:
            return cached
        k = min(CANDIDATE_K, len(train))
        train_f32 = np.asarray(train_vecs, dtype=np.float32)
        target_f32 = np.asarray(target_vecs, dtype=np.float32)
        labels = np.asarray([int(row["sealed_label"]) for row in train], dtype=np.int8)
        indices = np.full((len(targets), 3, k), -1, dtype=np.int32)
        scores = np.full((len(targets), 3, k), -np.inf, dtype=np.float32)
        pools = [np.arange(len(train)), np.flatnonzero(labels == 1), np.flatnonzero(labels == 0)]
        try:
            import faiss
            indexes = []
            for pool in pools:
                index = faiss.IndexFlatIP(train_f32.shape[1])
                index.add(train_f32[pool])
                indexes.append((index, pool))
            for start in range(0, len(targets), 64):
                end = min(start + 64, len(targets))
                queries = target_f32[start:end]
                for slot, (index, pool) in enumerate(indexes):
                    count = min(k, len(pool))
                    if count:
                        d, ix = index.search(queries, count)
                        indices[start:end, slot, :count] = pool[ix]
                        scores[start:end, slot, :count] = d
                print(f"semantic CPU index: {end}/{len(targets)} queries", flush=True)
            del indexes
            backend = "faiss_cpu_exact_global_and_per_class"
        except ImportError:
            for q in range(len(targets)):
                similarities = target_f32[q] @ train_f32.T
                for slot, pool in enumerate(pools):
                    count = min(k, len(pool))
                    if count:
                        local = similarities[pool]
                        chosen_local = np.argpartition(-local, count - 1)[:count]
                        chosen_local = chosen_local[np.lexsort((pool[chosen_local], -local[chosen_local]))]
                        chosen = pool[chosen_local]
                        indices[q, slot, :count] = chosen
                        scores[q, slot, :count] = similarities[chosen]
                del similarities
            backend = "numpy_one_query_at_a_time"
        del train_f32, target_f32, labels
        index_path.parent.mkdir(parents=True, exist_ok=True)
        temp_i = index_path.with_suffix(".partial.npy")
        temp_s = score_path.with_suffix(".partial.npy")
        with temp_i.open("wb") as f:
            np.save(f, indices, allow_pickle=False)
        with temp_s.open("wb") as f:
            np.save(f, scores, allow_pickle=False)
        temp_i.replace(index_path)
        temp_s.replace(score_path)
        manifest = {
            "spec": spec, "backend": backend,
            "indices_sha256": _file_hash(index_path), "scores_sha256": _file_hash(score_path),
            "shape": list(indices.shape),
        }
        _write_json_atomic(manifest_path, manifest)
        del indices, scores
        return load()


def _mmr(candidates, count: int, per_class: int | None, base):
    pool = list(candidates)
    selected = []
    while pool and len(selected) < count:
        chosen = selected if per_class is None else [x for x in selected if int(x["row"]["sealed_label"]) == per_class]
        def score(item):
            if not chosen:
                diversity = 0.0
            else:
                diversity = max(base.jaccard(item["features"]["tokens"], old["features"]["tokens"]) for old in chosen)
            return 0.6 * item["relevance"] - 0.4 * diversity
        best = max(pool, key=lambda item: (score(item), item["row"]["record_id"]))
        selected.append(best)
        pool.remove(best)
    return selected


def _retriever(base, setting: str, model_key: str, rank_map, train_ids, train_hashes):
    full = setting == "all_on"
    def retrieve_one(target, train_features):
        target_hash = target["code_sha256"]
        rank_sets = rank_map[target["record_id"]]
        global_pool = []
        for train_index, cosine in rank_sets["global"]:
            row, features = train_features[int(train_index)]
            if row["record_id"] != train_ids[int(train_index)] or row["code_sha256"] != train_hashes[int(train_index)]:
                raise ValueError("Train row order changed after semantic rankings were cached.")
            if row["code_sha256"] == target_hash:
                continue
            semantic = float(cosine)
            signals = {"semantic": semantic}
            relevance = (semantic + 1.0) / 2.0
            if full:
                target_features = base.features(target["code"])
                calls = base.jaccard(target_features["calls"], features["calls"])
                guards = base.jaccard(target_features["guards"], features["guards"])
                signals.update({"call": calls, "guard": guards})
                relevance = 0.55 * relevance + 0.30 * calls + 0.15 * guards
            global_pool.append({"row": row, "features": features, "signals": signals, "relevance": relevance, "semantic_score": semantic})
        global_pool.sort(key=lambda item: (-item["relevance"], item["row"]["record_id"]))
        initial = global_pool[:CANDIDATE_K]
        selected, fallback = [], []
        if full:
            for label, slot in ((1, "positive"), (0, "negative")):
                class_pool = [item for item in initial if int(item["row"]["sealed_label"]) == label]
                if len(class_pool) < 2:
                    fallback.append({"label": label, "reason": "global_top50_lacks_class", "available": len(class_pool)})
                    class_pool = []
                    for train_index, cosine in rank_sets[slot]:
                        row, features = train_features[int(train_index)]
                        if row["record_id"] != train_ids[int(train_index)] or row["code_sha256"] != train_hashes[int(train_index)]:
                            raise ValueError("Train row order changed after semantic rankings were cached.")
                        if row["code_sha256"] == target_hash:
                            continue
                        semantic = float(cosine)
                        target_features = base.features(target["code"])
                        calls = base.jaccard(target_features["calls"], features["calls"])
                        guards = base.jaccard(target_features["guards"], features["guards"])
                        relevance = 0.55 * ((semantic + 1.0) / 2.0) + 0.30 * calls + 0.15 * guards
                        class_pool.append({
                            "row": row, "features": features,
                            "signals": {"semantic": semantic, "call": calls, "guard": guards},
                            "relevance": relevance, "semantic_score": semantic,
                        })
                    class_pool.sort(key=lambda item: (-item["relevance"], item["row"]["record_id"]))
                if len(class_pool) < 2:
                    raise ValueError(f"Train pool lacks two references for label {label}, target {target['record_id']}.")
                selected.extend(_mmr(class_pool, 2, label, base))
        else:
            selected = initial[:1]
        demos = [{
            "record_id": item["row"]["record_id"], "label": int(item["row"]["sealed_label"]),
            "code": item["row"]["code"], "score": round(item["relevance"], 8),
            "signals": item["signals"], "semantic_score": round(item["semantic_score"], 8),
        } for item in selected]
        expected = 4 if full else 1
        if len(demos) != expected:
            raise RuntimeError(f"Expected {expected} demonstrations, selected {len(demos)}.")
        return {
            "record_id": target["record_id"],
            "retrieval_schema_version": base.RETRIEVAL_SCHEMA_VERSION,
            "dataset": target.get("dataset"), "split": target.get("split"),
            "code": target["code"], "code_sha256": target["code_sha256"],
            "retrieval_method": "semantic_call_guard_mmr" if full else "semantic_top1",
            "candidate_pool_size": len(initial), "per_class": 2 if full else None,
            "initial_candidate_ids": [item["row"]["record_id"] for item in initial],
            "retrieval_fallback": fallback, "selected_demos": demos,
        }
    return retrieve_one


def _saved_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def _prepared_artifacts_ready(output, paths, targets, dataset, setting, model_key):
    """Validate completed retrieval/prompts without loading a model or train data."""
    retrieval_path = output / "retrieval" / "retrievals.jsonl"
    prompt_path = output / "prompts" / "prompts.jsonl"
    if not retrieval_path.is_file() or not prompt_path.is_file():
        return False, "retrieval/prompts not both present"
    schemas = {f"ablation_v3_{dataset}_{setting}_{model_key}_v1", f"ablation_v3_{setting}_{model_key}_v1"}
    expected = {target["record_id"]: target["code_sha256"] for target in targets}
    if not expected:
        return False, "target cohort is empty"
    seen = set()
    expected_demos = 4 if setting == "all_on" else 1
    instruction = paths["gepa_instruction"].read_text(encoding="utf-8").strip() if setting == "all_on" else (
        paths["contract"] / "prompt_goc_v1_legacy.txt"
    ).read_text(encoding="utf-8").strip().replace(
        "output either 'Vulnerable' or 'Non-vulnerable'", "output either '1' (Vulnerable) or '0' (Non-vulnerable)"
    )
    try:
        for retrieval, prompt in zip_longest(_saved_jsonl(retrieval_path), _saved_jsonl(prompt_path)):
            if retrieval is None or prompt is None:
                return False, "retrieval/prompt counts differ"
            record_id = retrieval.get("record_id")
            if record_id not in expected or record_id in seen or prompt.get("record_id") != record_id:
                return False, "retrieval/prompt target IDs do not match"
            if retrieval.get("retrieval_schema_version") not in schemas:
                return False, "retrieval schema/model/setting differs"
            if any(row.get("code_sha256") != expected[record_id] for row in (retrieval, prompt)):
                return False, "target code hash differs"
            demos = retrieval.get("selected_demos", [])
            if len(demos) != expected_demos or prompt.get("selected_demos") != demos:
                return False, "demonstrations differ from expected arm"
            if setting == "all_on" and sorted(int(demo["label"]) for demo in demos) != [0, 0, 1, 1]:
                return False, "all-on demonstrations are not class-stratified"
            text = prompt.get("prompt", "")
            if not text or _digest(text) != prompt.get("prompt_sha256") or instruction not in text:
                return False, "prompt content/hash/instruction differs"
            if prompt.get("security_cot") is not (setting == "all_on"):
                return False, "prompt security-CoT setting differs"
            seen.add(record_id)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return False, f"unreadable preparation artifact: {type(exc).__name__}"
    if seen != set(expected):
        return False, f"prepared target coverage {len(seen)}/{len(expected)}"
    return True, f"validated {len(seen)} retrievals and prompts"


def _find_saved_v3_roots(input_root):
    """Find attached Kaggle Notebook Outputs, including linked mount paths."""
    roots, visited = [], set()
    for directory, children, _ in os.walk(input_root, followlinks=True):
        path = Path(directory)
        try:
            resolved = path.resolve()
        except (OSError, RuntimeError):
            children[:] = []
            continue
        if resolved in visited:
            children[:] = []
            continue
        visited.add(resolved)
        if path.name == "Ablation_V3" and (
            "shared_cache" in children or any((path / dataset / "outputs").is_dir() for dataset in ("Devign", "Reveal"))
        ):
            roots.append(path)
            children[:] = []
    return sorted(roots)


def _copy_saved_files(source, destination, missing_only=False):
    copied = 0
    for directory, _, names in os.walk(source):
        relative = Path(directory).relative_to(source)
        for name in names:
            original, target = Path(directory) / name, destination / relative / name
            if missing_only and target.exists():
                continue
            if original.resolve() == target.resolve():
                continue
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError(f"Saved output destination escapes workspace: {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, target)
            copied += 1
    return copied


def _recover_prepared_manifest(output, paths, targets, config, setting, model_key, source):
    path = output / "ablation_v3_manifest.json"
    manifest = {}
    if path.is_file():
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                manifest = {}
        except (OSError, ValueError):
            pass
    manifest.update({
        "pipeline": "GRACE_Ablation_V3_semantic_encoder_comparison",
        "status": "prepared_before_inference", "dataset": config.dataset, "split": config.split,
        "setting": setting, "semantic_model": MODEL_SPECS[model_key], "semantic_model_key": model_key,
        "target_count": len(targets), "evaluation": None, "preparation_reused": True,
        "recovered_from": str(source),
        "artifacts": {
            "targets": str(paths["targets"]), "cpg": str(paths["cpg"]), "graphverb": str(paths["graphverb"]),
            "retrievals": str(output / "retrieval/retrievals.jsonl"),
            "prompts": str(output / "prompts/prompts.jsonl"), "responses": None,
        },
        "config": asdict(config) | {"root": str(config.root)},
    })
    _write_json_atomic(path, manifest)
    return manifest


def _run_variant(root: Path, dataset: str, setting: str, model_key: str, run_inference: bool,
                 resume_sources=()) -> dict[str, Any]:
    if dataset not in {"devign", "reveal"}:
        raise ValueError(f"Unsupported dataset: {dataset}")
    if setting not in {"all_on", "all_off"}:
        raise ValueError(f"Unsupported setting: {setting}")
    dataset_dir = dataset.capitalize()
    cfg_placeholder = None
    base = _model_module(root, dataset)
    config = base.PipelineConfig(
        root=root, dataset=dataset, split="test", workers=1,
        run_inference=run_inference, max_targets=None
    )
    original_names = ["paths", "retrieve_one", "run_prompts", "RETRIEVAL_SCHEMA_VERSION", "write_json"]
    if dataset == "Reveal":
        original_names += ["run_inference", "evaluate"]
    original = {name: getattr(base, name) for name in original_names}
    original_paths = base.paths
    original_write_json = base.write_json
    output = V3_ROOT / dataset_dir / "outputs" / setting / model_key / "test"
    output.mkdir(parents=True, exist_ok=True)
    model_info = MODEL_SPECS[model_key]

    def v3_paths(cfg):
        result = original_paths(cfg)
        result["output"] = output
        return result

    def v3_write_json(path, value):
        if Path(path).name == "full_cai_tien_manifest.json":
            value["pipeline"] = "GRACE_Ablation_V3_semantic_encoder_comparison"
            value["semantic_model"] = model_info
            value["semantic_model_key"] = model_key
            value["setting"] = setting
            value["embedding_cache"] = str(CACHE_ROOT / "embeddings" / dataset / model_key)
            value["full_vs_off_semantics"] = (
                "all_on: semantic + current call/guard retrieval signals, stratified 2+2, MMR, GEPA, GraphVerb slice, security CoT"
                if setting == "all_on" else
                "all_off: selected semantic model only, one top-1 demonstration, legacy prompt, raw graph context; C4 metrics remain enabled"
            )
            path = Path(path).with_name("ablation_v3_manifest.json")
        return original_write_json(path, value)

    try:
        paths = original_paths(config)
        required_inputs = [paths[key] for key in (
            "targets", "labels", "cpg", "graphverb", "prompt_template",
            "gepa_instruction", "gepa_manifest", "shared_contract", "test_manifest",
        )]
        if setting == "all_off":
            required_inputs.append(paths["contract"] / "prompt_goc_v1_legacy.txt")
        missing_inputs = [str(path) for path in required_inputs if not path.is_file()]
        if missing_inputs:
            raise FileNotFoundError(
                "Missing preparation inputs; fix the attached bundle before running embeddings/retrieval:\n"
                + "\n".join(missing_inputs)
            )
        evaluation, _ = base.load_contract(config, paths)
        targets = base.read_jsonl(paths["targets"])
        base.validate_target_rows(targets, config)
        if not run_inference:
            for source in (output, *(source / dataset_dir / "outputs" / setting / model_key / "test" for source in resume_sources)):
                ready, reason = _prepared_artifacts_ready(source, paths, targets, dataset, setting, model_key)
                if ready:
                    if source.resolve() != output.resolve():
                        _copy_saved_files(source, output)
                    print(f"Reusing prepared {dataset}/{setting}/{model_key}: {reason}; source={source}", flush=True)
                    return _recover_prepared_manifest(output, paths, targets, config, setting, model_key, source)
        for saved_root in resume_sources:
            for category in ("embeddings", "rankings"):
                source = saved_root / "shared_cache" / category / dataset / model_key
                destination = CACHE_ROOT / category / dataset / model_key
                if source.is_dir():
                    copied = _copy_saved_files(source, destination, missing_only=True)
                    if copied:
                        print(f"Restored {copied} {category} cache files from {source}; cache hashes will be checked", flush=True)
        train = base.load_contract_train_rows(config, evaluation)
        if not targets or not train:
            raise ValueError("Empty target or training cohort.")
        train_vecs, target_vecs, embedding_meta = _ensure_embeddings(dataset, model_key, train, targets)
        rank_result = _ensure_rankings(dataset, model_key, train, targets, train_vecs, target_vecs, embedding_meta)
        indices, scores, ranking_manifest = rank_result
        rank_map = {}
        for pos, target in enumerate(targets):
            row_sets = {}
            for slot, name in enumerate(("global", "positive", "negative")):
                row_sets[name] = [
                    (int(i), float(score)) for i, score in zip(indices[pos, slot], scores[pos, slot])
                    if int(i) >= 0
                ]
            rank_map[target["record_id"]] = row_sets
        del train_vecs, target_vecs, indices, scores
        gc.collect()

        train_ids = [row["record_id"] for row in train]
        train_hashes = [row["code_sha256"] for row in train]
        base.paths = v3_paths
        base.RETRIEVAL_SCHEMA_VERSION = f"ablation_v3_{dataset}_{setting}_{model_key}_v1"
        base.retrieve_one = _retriever(base, setting, model_key, rank_map, train_ids, train_hashes)
        base.write_json = v3_write_json
        if setting == "all_off":
            single = _single_addition_module(root, dataset)
            base.run_prompts = single._prompt_runner(base, "grace_baseline")
        if dataset == "Reveal":
            ablation_runner_path = root / "Graduation-Project" / "Ablation_V2" / dataset_dir / "Ablations" / "ablation_runner.py"
            spec = importlib.util.spec_from_file_location(f"ablation_v3_reveal_stream_{os.getpid()}_{time.time_ns()}", ablation_runner_path)
            if spec is None or spec.loader is None:
                raise ImportError(f"Cannot load Reveal streaming inference helper: {ablation_runner_path}")
            helper = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = helper
            spec.loader.exec_module(helper)
            base.run_inference = lambda cfg, prompts, ev, out: helper._run_inference_streaming(base, cfg, prompts, ev, out)
            base.evaluate = lambda responses, labels, out: helper._evaluate_streaming(base, responses, labels, out)

        manifest = base.run_pipeline(config)
        manifest_path = output / "ablation_v3_manifest.json"
        if not manifest_path.is_file():
            raise RuntimeError("Ablation V3 manifest was not written.")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["embedding_cache_reused"] = embedding_meta["cache_reused"]
        manifest["preparation_reused"] = False
        manifest["semantic_rank_cache_backend"] = ranking_manifest.get("backend", "cache_reused")
        manifest["target_count"] = len(targets)
        manifest["train_count"] = len(train)
        manifest["status"] = "complete" if run_inference else "prepared_before_inference"
        _write_json_atomic(manifest_path, manifest)
        return manifest
    finally:
        for name, value in original.items():
            setattr(base, name, value)


def run_notebook(root: str | Path, dataset: str, setting: str, run_inference: bool = False,
                 resume_inputs: str | Path | None = None) -> list[dict[str, Any]]:
    root = Path(root).resolve()
    global ROOT, V3_ROOT, CACHE_ROOT, RUNTIME_ROOT
    ROOT = root
    V3_ROOT = root / "Graduation-Project" / "Ablation_V3"
    CACHE_ROOT = V3_ROOT / "shared_cache"
    RUNTIME_ROOT = V3_ROOT / "runtime"
    resume_root = Path(resume_inputs) if resume_inputs is not None else Path("/kaggle/input")
    resume_sources = _find_saved_v3_roots(resume_root) if resume_root.is_dir() else []
    if os.environ.get("ALLOW_TEST_AFTER_FREEZE") != "1":
        raise RuntimeError(
            "Frozen test execution is disabled. Set ALLOW_TEST_AFTER_FREEZE=1 in the notebook after verifying the arm definitions."
        )
    results = []
    for model_key in ("bge_code_v1", "codet5_base"):
        print(f"Starting {dataset}/{setting}/{model_key}", flush=True)
        result = _run_variant(root, dataset, setting, model_key, run_inference, resume_sources)
        results.append(result)
    return results


