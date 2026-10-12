"""Frozen V2 three-view retrieval: BGE, lexical BM25, and SimSBT BM25."""
from __future__ import annotations
from typing import Any
import numpy as np

def sbt_trigrams(text: str) -> list[str]:
    tokens = text.split()
    return tokens if len(tokens) < 3 else [" ".join(tokens[i:i + 3]) for i in range(len(tokens) - 2)]

def make_retriever(pool: list[dict[str, Any]], vectors: np.ndarray, codes: dict[str, str], sbt: dict[str, str]):
    import faiss
    from rank_bm25 import BM25Okapi
    by_label = {label: [row for row in pool if row["target"] == label] for label in (0, 1)}
    indexes, lexical, syntactic = {}, {}, {}
    for label, rows in by_label.items():
        matrix = np.asarray([vectors[row["vector_index"]] for row in rows], dtype=np.float32).copy(); faiss.normalize_L2(matrix)
        index = faiss.IndexHNSWFlat(matrix.shape[1], 32, faiss.METRIC_INNER_PRODUCT); index.hnsw.efSearch = 96; index.add(matrix)
        indexes[label] = (index, rows)
        lexical[label] = BM25Okapi([codes[row["record_id"]].split() for row in rows])
        syntactic[label] = BM25Okapi([sbt_trigrams(sbt[row["record_id"]]) for row in rows])
    def retrieve(query: dict[str, Any]) -> list[dict[str, Any]]:
        vector = np.asarray(vectors[query["vector_index"]], dtype=np.float32).reshape(1, -1).copy(); faiss.normalize_L2(vector); demos = []
        for label in (1, 0):
            index, rows = indexes[label]; _, semantic_ids = index.search(vector, min(50, len(rows)))
            semantic_rank = {int(item): rank for rank, item in enumerate(semantic_ids[0]) if item >= 0}
            lex = lexical[label].get_scores(codes[query["record_id"]].split()); syn = syntactic[label].get_scores(sbt_trigrams(sbt[query["record_id"]]))
            lex_rank = {int(item): rank for rank, item in enumerate(np.argsort(lex)[::-1][:50])}; syn_rank = {int(item): rank for rank, item in enumerate(np.argsort(syn)[::-1][:50])}
            scored = sorted(((item, .5/(60+semantic_rank.get(item,9999)) + .25/(60+lex_rank.get(item,9999)) + .25/(60+syn_rank.get(item,9999))) for item in set(semantic_rank)|set(lex_rank)|set(syn_rank)), key=lambda pair: pair[1], reverse=True)[:50]
            chosen = []
            while scored and len(chosen) < 2:
                best = max(scored, key=lambda pair: .6*pair[1] - .4*max([float(np.dot(vectors[rows[pair[0]]["vector_index"]], vectors[rows[old]["vector_index"]])) for old,_ in chosen] or [0.0])); chosen.append(best); scored.remove(best)
            demos.extend({"record_id": rows[item]["record_id"], "label": "Vulnerable" if label else "Non-vulnerable", "score": float(score)} for item,score in chosen)
        return demos
    return retrieve
