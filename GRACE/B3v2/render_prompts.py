#!/usr/bin/env python3
"""Render B3-family prompts from the reviewed v2 pair pool.

Per target: rank pool pairs by mean token-set Jaccard to the target (J(T_x,T_v)+J(T_x,T_n))/2 (no label
is used), and take the highest-ranked pair whose full prompt fits the token budget without truncating the
demos or the key difference. All four arms of one target use that same pair.
Output: GRACE/output/b3v2/prompts/<arm>/<dataset>/<split>/prompts.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRACE = HERE.parent
sys.path[:0] = [str(HERE), str(GRACE / "shared/diagnostic_kit/src"), str(GRACE / "shared/kaggle_workflow")]

from grace_diag.contrastive_pair_builder import normalize_code_tokens  # noqa: E402
from grace_diag.probes import render_arm  # noqa: E402
from grace_diag.token_budget import TokenCounter  # noqa: E402
from key_difference import build_key_difference  # noqa: E402
from review_sim import payload_hash  # noqa: E402

POOL = GRACE / "output/b3v2/pool"
OUT = GRACE / "output/b3v2/prompts"
SPECS = GRACE / "data/specs"
ARMS_BY_SPLIT = {"validation": ("B3", "B3-nodiff"), "test": ("B3", "B3-nodiff", "B3-swap", "B3-flip")}


def sha(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def load_bank(dataset):
    rows = {}
    with (GRACE / f"output/local_full/donor_bank/{dataset}_new_bank.jsonl").open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            rows[d["id"]] = {**d, "function_uid": d["id"]}
    return rows


def validate_pair(p, bank, dataset):
    """v2 contract: donors in the frozen train bank with labels 1/0, hashes equal, key difference reproducible,
    two distinct approving reviews bound to the payload hash."""
    if p["dataset"] != dataset or p["vulnerable_id"] == p["patched_id"]:
        raise ValueError("dataset/id mismatch")
    v, n = bank[p["vulnerable_id"]], bank[p["patched_id"]]
    if int(v["target"]) != 1 or int(n["target"]) != 0:
        raise ValueError("labels must be vulnerable=1, counterpart=0")
    if p["before_sha256"] != sha(v["func"]) or p["after_sha256"] != sha(n["func"]):
        raise ValueError("code hash mismatch")
    subject = (p["source"] or {}).get("commit_subject")
    if build_key_difference(v["func"], n["func"], subject)["text"] != p["key_difference"]["text"]:
        raise ValueError("key difference is not reproducible")
    rev = p["reviews"]
    ph = payload_hash(p)
    if len(rev) != 2 or len({r["reviewer"] for r in rev}) != 2 or any(
            r["decision"] != "approve" or r["payload_sha256"] != ph for r in rev):
        raise ValueError("two distinct approving reviews bound to the payload are required")
    return v, n


def main(dataset: str, split: str, limit: int = 0):
    runtime = json.loads((GRACE / "shared/kaggle_workflow/inference_runtime_lock.json").read_text(encoding="utf-8"))
    tok = runtime["tokenizer"]
    counter = TokenCounter(tok["repo"], revision=tok["revision"])
    if counter.approx or not counter.tok.chat_template:
        raise RuntimeError("exact tokenizer with chat template required")
    counter.count = lru_cache(maxsize=200000)(counter.count)
    bank = load_bank(dataset)
    pool = [json.loads(l) for l in (POOL / f"accepted_{dataset}.jsonl").open(encoding="utf-8")]
    entries = []
    stats = Counter()
    for p in pool:
        v, n = validate_pair(p, bank, dataset)
        stats["validated"] += 1
        tv, tn = counter.count(v["func"].strip()), counter.count(n["func"].strip())
        td = counter.count("Key difference: " + p["key_difference"]["text"])
        if tv > 1500 or tn > 1500 or td > 500:
            stats["too_long_for_budget"] += 1
            continue
        entries.append({"pair": p, "demos": [v, n], "tokens": [set(normalize_code_tokens(v["func"])),
                                                                 set(normalize_code_tokens(n["func"]))]})
    stats["feasible_pairs"] = len(entries)
    print(dataset, dict(stats), flush=True)
    if not entries:
        raise SystemExit("empty pool")
    arms = ARMS_BY_SPLIT[split]
    outs = {a: [] for a in arms}
    chosen = Counter()
    fallbacks = 0
    with (SPECS / f"{dataset}_{split}_15arms.jsonl").open(encoding="utf-8") as f:
        for i, line in enumerate(f):
            if limit and i >= limit:
                break
            spec = json.loads(line)
            target = {k: spec[k] for k in ("id", "query_code", "nodes", "edges")}
            q = set(normalize_code_tokens(target["query_code"]))
            def score(e):
                s = 0.0
                for t in e["tokens"]:
                    s += (len(q & t) / len(q | t)) if q and t else 0.0
                return s / 2
            ranked = sorted(entries, key=lambda e: (-score(e), e["pair"]["pair_id"]))
            picked = None
            for rank, e in enumerate(ranked):
                spec_b3 = {**target, "demonstrations_pair": e["demos"], "security_difference": e["pair"]["key_difference"]["text"]}
                try:
                    rows = {}
                    for arm in arms:
                        r = render_arm(spec_b3, arm, counter=counter)
                        ev = r.evidence
                        if ev["truncated"]["demo"] or (ev["demo"].get("diff_block") or {}).get("truncated"):
                            raise ValueError("demo truncated")
                        rows[arm] = r
                    picked = (e, rows, rank)
                    break
                except ValueError:
                    continue
            if picked is None:
                raise RuntimeError("no pair fits the budget for target " + target["id"])
            e, rows, rank = picked
            fallbacks += rank > 0
            chosen[e["pair"]["pair_id"]] += 1
            for arm, r in rows.items():
                outs[arm].append({"id": str(target["id"]), "prompt": r.prompt, "prompt_sha256": r.evidence["prompt_sha256"],
                                  "demo_ids": [d["function_uid"] for d in e["demos"]], "pair_id": e["pair"]["pair_id"]})
            if (i + 1) % 250 == 0:
                print(dataset, split, i + 1, "targets; distinct pairs used", len(chosen), "fallbacks", fallbacks, flush=True)
    for arm, rows in outs.items():
        path = OUT / arm / dataset / split / "prompts.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = {"dataset": dataset, "split": split, "targets": len(outs[arms[0]]), "feasible_pairs": len(entries),
               "distinct_pairs_used": len(chosen), "budget_fallbacks": fallbacks,
               "top_pairs": chosen.most_common(5)}
    (OUT / f"summary_{dataset}_{split}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", choices=("devign", "reveal"))
    ap.add_argument("split", choices=("validation", "test"))
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    main(a.dataset, a.split, a.limit)
