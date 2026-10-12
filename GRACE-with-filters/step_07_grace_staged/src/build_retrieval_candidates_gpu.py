"""Stage 02: checkpointed BGE/lexical/SimSBT retrieval with real GPU dense search.

The dense BGE top-50 search runs through FAISS GPU.  Exact BM25-style lexical
and SimSBT scores are sparse matrix multiplications in batches, not one
rank_bm25 Python loop per query.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def trigrams(text: str) -> list[str]:
    tokens = text.split()
    return tokens if len(tokens) < 3 else [" ".join(tokens[i:i + 3]) for i in range(len(tokens) - 2)]


def stable_pool_id(rows: list[dict[str, Any]]) -> str:
    return hashlib.sha256("|".join(sorted(row["code_hash"] for row in rows)).encode()).hexdigest()


class SparseBM25:
    """BM25 document matrix; score batches using sparse Q @ D.T multiplication."""
    def __init__(self, token_rows: list[list[str]], k1: float = 1.5, b: float = 0.75):
        vocab: dict[str, int] = {}
        row_ids: list[int] = []; col_ids: list[int] = []; values: list[float] = []
        for row_id, tokens in enumerate(token_rows):
            for token, count in Counter(tokens).items():
                col = vocab.setdefault(token, len(vocab)); row_ids.append(row_id); col_ids.append(col); values.append(float(count))
        self.vocab = vocab; self.n_docs = len(token_rows)
        counts = csr_matrix((values, (row_ids, col_ids)), shape=(self.n_docs, len(vocab)), dtype=np.float32)
        doc_lengths = np.asarray(counts.sum(axis=1)).ravel(); average_length = float(doc_lengths.mean()) or 1.0
        document_frequency = np.asarray((counts > 0).sum(axis=0)).ravel()
        idf = np.log(1.0 + (self.n_docs - document_frequency + 0.5) / (document_frequency + 0.5)).astype(np.float32)
        count_rows = np.repeat(np.arange(self.n_docs), np.diff(counts.indptr))
        denom = counts.data + k1 * (1.0 - b + b * doc_lengths[count_rows] / average_length)
        weighted = counts.data * (k1 + 1.0) / denom * idf[counts.indices]
        self.documents = csr_matrix((weighted, counts.indices.copy(), counts.indptr.copy()), shape=counts.shape, dtype=np.float32)

    def score(self, token_rows: list[list[str]]) -> np.ndarray:
        row_ids: list[int] = []; col_ids: list[int] = []; values: list[float] = []
        for row_id, tokens in enumerate(token_rows):
            for token, count in Counter(tokens).items():
                col = self.vocab.get(token)
                if col is not None:
                    row_ids.append(row_id); col_ids.append(col); values.append(float(count))
        queries = csr_matrix((values, (row_ids, col_ids)), shape=(len(token_rows), len(self.vocab)), dtype=np.float32)
        return (queries @ self.documents.T).toarray()


def top_indices(scores: np.ndarray, count: int = 50) -> np.ndarray:
    count = min(count, scores.shape[1])
    unsorted = np.argpartition(scores, -count, axis=1)[:, -count:]
    selected = np.take_along_axis(scores, unsorted, axis=1)
    return np.take_along_axis(unsorted, np.argsort(selected, axis=1)[:, ::-1], axis=1)


class LabelIndex:
    def __init__(self, rows: list[dict[str, Any]], vectors: np.ndarray):
        import faiss
        if faiss.get_num_gpus() < 1:
            raise RuntimeError("No FAISS GPU detected. Enable a Kaggle GPU and install faiss-gpu-cu12.")
        self.rows = rows
        self.vectors = np.asarray([vectors[row["vector_index"]] for row in rows], dtype=np.float32).copy()
        faiss.normalize_L2(self.vectors)
        cpu_index = faiss.IndexFlatIP(self.vectors.shape[1])
        self.index = faiss.index_cpu_to_all_gpus(cpu_index)
        self.index.add(self.vectors)
        self.lexical = SparseBM25([row["code"].split() for row in rows])
        self.syntactic = SparseBM25([trigrams(row["simsbt"]) for row in rows])

    def ranks(self, queries: list[dict[str, Any]], vectors: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        import faiss
        q = np.asarray([vectors[row["vector_index"]] for row in queries], dtype=np.float32).copy(); faiss.normalize_L2(q)
        _, semantic = self.index.search(q, min(50, len(self.rows)))
        lexical = top_indices(self.lexical.score([row["code"].split() for row in queries]))
        syntactic = top_indices(self.syntactic.score([trigrams(row["simsbt"]) for row in queries]))
        return semantic, lexical, syntactic


def select_demos(index: LabelIndex, semantic: np.ndarray, lexical: np.ndarray, syntactic: np.ndarray) -> list[dict[str, Any]]:
    ranks = [{int(item): rank for rank, item in enumerate(items) if item >= 0} for items in (semantic, lexical, syntactic)]
    scored = [(item, .5 / (60 + ranks[0].get(item, 9999)) + .25 / (60 + ranks[1].get(item, 9999)) + .25 / (60 + ranks[2].get(item, 9999))) for item in set(ranks[0]) | set(ranks[1]) | set(ranks[2])]
    scored.sort(key=lambda pair: pair[1], reverse=True); chosen: list[tuple[int, float]] = []
    while scored and len(chosen) < 2:
        item = max(scored, key=lambda pair: .6 * pair[1] - .4 * max([float(np.dot(index.vectors[pair[0]], index.vectors[old])) for old, _ in chosen] or [0.0]))
        chosen.append(item); scored.remove(item)
    return [{"record_id": index.rows[item]["record_id"], "label": "Vulnerable" if index.rows[item]["target"] else "Non-vulnerable", "score": float(score)} for item, score in chosen]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", type=Path, required=True); parser.add_argument("--bge-vectors", type=Path, required=True)
    parser.add_argument("--simsbt", type=Path, required=True); parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, default=256)
    options = parser.parse_args()
    units = read_jsonl(options.units); vectors = np.load(options.bge_vectors, mmap_mode="r")
    sim = {row["record_id"]: str(row.get("simsbt", "")) for row in read_jsonl(options.simsbt)}
    for row in units:
        if row["record_id"] not in sim: raise ValueError(f"Missing SimSBT for {row['record_id']}")
        row["simsbt"] = sim[row["record_id"]]
    completed = {row["execution_unit_id"] for row in read_jsonl(options.output)} if options.output.exists() else set()
    train = [row for row in units if row["split"] == "train"]
    jobs = [([row for row in train if row["oof_fold"] == fold], [row for row in train if row["oof_fold"] != fold], f"oof-fold-{fold}") for fold in range(5)]
    jobs.append(([row for row in units if row["split"] != "train"], train, "holdout"))
    options.output.parent.mkdir(parents=True, exist_ok=True)
    with options.output.open("a", encoding="utf-8") as handle:
        for queries, pool, name in jobs:
            pending = [row for row in queries if row["execution_unit_id"] not in completed]
            if not pending: print(f"{name}: already complete", flush=True); continue
            print(f"{name}: building GPU/CPU retrieval indexes for {len(pool)} demos; {len(pending)} queries remain", flush=True)
            indexes = {label: LabelIndex([row for row in pool if row["target"] == label], vectors) for label in (0, 1)}; pool_id = stable_pool_id(pool)
            for start in range(0, len(pending), options.batch_size):
                batch = pending[start:start + options.batch_size]; all_ranks = {label: indexes[label].ranks(batch, vectors) for label in (0, 1)}
                for position, query in enumerate(batch):
                    demos = []
                    for label in (1, 0): demos.extend(select_demos(indexes[label], *(rank[position] for rank in all_ranks[label])))
                    handle.write(json.dumps({"execution_unit_id": query["execution_unit_id"], "code_hash": query["code_hash"], "retrieval_pool_id": pool_id, "demos": demos}, sort_keys=True) + "\n")
                handle.flush(); print(f"{name}: {min(start + len(batch), len(pending))}/{len(pending)} queries; checkpoint saved", flush=True)
    print(f"Complete: {options.output}", flush=True)
    return 0


if __name__ == "__main__": raise SystemExit(main())
