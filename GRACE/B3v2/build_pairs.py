#!/usr/bin/env python3
"""Build candidate contrastive pairs (vulnerable donor, non-vulnerable donor) for Devign and ReVeal.

Devign  : the vulnerable donor's post-patch function is reconstructed from the fix commit
          (recover_train_patch_pairs.py), and a pair exists only when the reconstructed function equals
          a NON-vulnerable train donor after C tokenisation. Key difference uses the commit message.
ReVeal  : the metadata carries no commit, so each vulnerable donor is paired with the non-vulnerable
          donor chosen by GRACE's own retrieval (whitened CodeT5 top-50 -> top-5 -> 0.7 Jaccard +
          0.3 AST rerank, non-vulnerable donors only). These are similarity pairs, not patch pairs.

Outputs one JSONL per dataset in GRACE/output/b3v2/pairs/ (all pairs are UNREVIEWED).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
GRACE = HERE.parent
sys.path[:0] = [str(HERE), str(GRACE / "B3s/B3"), str(GRACE / "shared")]

import recover_train_patch_pairs as R  # noqa: E402
from key_difference import build_key_difference  # noqa: E402

BANK = {d: GRACE / "output/local_full/donor_bank" / f"{d}_new_bank.jsonl" for d in ("devign", "reveal")}
RECOVERY = GRACE / "output/b3v2/recovery"
OUT = GRACE / "output/b3v2/pairs"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_bank(dataset: str):
    rows = {}
    with BANK[dataset].open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            rows[d["id"]] = d
    return rows


def write_jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def devign(args) -> dict:
    bank = load_bank("devign")
    nonvuln = defaultdict(list)
    for uid, d in bank.items():
        if int(d["target"]) == 0:
            nonvuln[tuple(R.tokenize(d["func"]))].append(uid)
    stats = Counter()
    pairs = []
    with (RECOVERY / "devign_patched_review_pairs.jsonl").open(encoding="utf-8") as f:
        for line in f:
            c = json.loads(line)
            stats["reconstructed"] += 1
            vid = c["id"]
            if vid not in bank or int(bank[vid]["target"]) != 1:
                stats["skip_not_vulnerable_donor"] += 1
                continue
            hits = [u for u in nonvuln.get(tuple(R.tokenize(c["patched_code"])), []) if u != vid]
            if not hits:
                stats["no_nonvuln_counterpart"] += 1
                continue
            patched_id = sorted(hits)[0]
            before, after = bank[vid]["func"], bank[patched_id]["func"]
            try:
                kd = build_key_difference(before, after, c.get("commit_subject"))
            except ValueError:
                stats["no_substantive_change"] += 1
                continue
            stats["paired"] += 1
            pairs.append({
                "dataset": "devign", "pair_id": f"devign_{vid.split(':')[-1]}_{patched_id.split(':')[-1]}",
                "method": "devign-patch-reconstruction", "evidence_level": "patch_reconstructed",
                "vulnerable_id": vid, "patched_id": patched_id,
                "before_sha256": sha(before), "after_sha256": sha(after),
                "source": {"repository": c["repo"], "project": c["project"], "fix_commit": c["commit_id"],
                           "patch_file": c["patch_file"], "function": c.get("function_name"),
                           "commit_subject": c.get("commit_subject"), "source_url": c.get("source_commit_url")},
                "key_difference": kd, "reviews": [],
            })
    write_jsonl(OUT / "devign_pairs.jsonl", pairs)
    stats["vulnerable_donors"] = sum(1 for d in bank.values() if int(d["target"]) == 1)
    return dict(stats)


def reveal(args) -> dict:
    from embedding_engine import apply_whitening, compute_whitening_kernel
    from retrieval_engine import compute_hybrid_score

    bank = load_bank("reveal")
    cache = GRACE / "output/local_full/reveal/embedding_cache/train"
    manifest = json.loads((cache / "manifest.json").read_text(encoding="utf-8"))
    vectors = np.load(cache / "vectors.npy", mmap_mode="r")
    row_of = {r["id"]: i for i, r in enumerate(manifest["rows"])}
    ids = list(bank)
    for uid in ids:
        if uid not in row_of or manifest["rows"][row_of[uid]]["code_sha256"] != sha(bank[uid]["func"]):
            raise ValueError("embedding cache does not match the donor bank: " + uid)
    raw = np.asarray(vectors[[row_of[u] for u in ids]], dtype=np.float64)
    mu, w = compute_whitening_kernel(raw, target_dim=256)
    vec = apply_whitening(raw, mu, w)
    is_vuln = np.array([int(bank[u]["target"]) == 1 for u in ids])
    code_hash = [sha(bank[u]["func"]) for u in ids]
    nv_idx = np.flatnonzero(~is_vuln)
    stats = Counter()
    pairs = []
    for qi in np.flatnonzero(is_vuln):
        q = bank[ids[qi]]
        sims = vec[nv_idx] @ vec[qi]
        order = np.argsort(-sims)
        pool = [nv_idx[k] for k in order if code_hash[nv_idx[k]] != code_hash[qi]][:50]
        top5 = pool[:5]
        best, best_meta = None, None
        for ci in top5:
            c = bank[ids[ci]]
            hyb, jac, ast = compute_hybrid_score(q["func"], q.get("ast_repr", ""), c["func"], c.get("ast_repr", ""))
            if best is None or hyb > best_meta["hybrid"]:
                best, best_meta = ci, {"hybrid": float(hyb), "jaccard": float(jac), "ast": float(ast),
                                       "semantic": float(vec[ci] @ vec[qi])}
        stats["queries"] += 1
        c = bank[ids[best]]
        try:
            kd = build_key_difference(q["func"], c["func"], None)
        except ValueError:
            stats["no_substantive_change"] += 1
            continue
        stats["paired"] += 1
        pairs.append({
            "dataset": "reveal", "pair_id": f"reveal_{ids[qi].split(':')[-1]}_{ids[best].split(':')[-1]}",
            "method": "reveal-similar-retrieval", "evidence_level": "similarity_only",
            "vulnerable_id": ids[qi], "patched_id": ids[best],
            "before_sha256": sha(q["func"]), "after_sha256": sha(c["func"]),
            "source": {"retrieval": best_meta, "note": "ReVeal metadata has no commit; not a verified patch pair"},
            "key_difference": kd, "reviews": [],
        })
    write_jsonl(OUT / "reveal_pairs.jsonl", pairs)
    stats["vulnerable_donors"] = int(is_vuln.sum())
    return dict(stats)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", choices=("devign", "reveal"))
    a = ap.parse_args()
    res = devign(a) if a.dataset == "devign" else reveal(a)
    print(json.dumps({a.dataset: res}, indent=2))
