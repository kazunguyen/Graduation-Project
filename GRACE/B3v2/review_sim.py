#!/usr/bin/env python3
"""AI-simulated dual review of candidate contrastive pairs.

IMPORTANT: this is NOT a human review. Two simulated reviewer roles ("sim-reviewer-A", "sim-reviewer-B")
are *simulated by an AI assistant* at the user's request; every record is stamped
`"simulated_by_ai": true`. The thesis must not describe these decisions as human review, and this step is
completely separate from the human blind review in Step 8.

sim-reviewer-A  checks the pair is a minimal pair of the SAME function (name, token similarity, edit count,
                key difference quotes only real changed lines).
sim-reviewer-B  checks the change is security-relevant and in the fixing direction (guard/bounds/NULL/init/
                type/size classes, no guard removed), and records how strong the source evidence is.
A pair enters the pool only if both approve.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRACE = HERE.parent
sys.path.insert(0, str(HERE))
from key_difference import COSMETIC, KEYWORDS, build_key_difference, is_ident, tokenize  # noqa: E402

PAIRS = GRACE / "output/b3v2/pairs"
POOL = GRACE / "output/b3v2/pool"
STRONG_KINDS = {"bounds_check", "boundary_condition", "null_check", "size_clamped", "resource_release", "zero_init",
                "initialization", "integer_type", "cast_added", "constant_changed", "error_check",
                "condition_strengthened", "condition_added", "control_flow_exit"}
WEAK_KINDS = {"call_added", "call_removed", "argument_changed", "variable_changed", "statement_added",
              "statement_removed", "call_target_changed"}
SECURITY_KINDS = STRONG_KINDS | WEAK_KINDS
# Only words that name a weakness count as commit-message evidence ("fix", "check", "error" are too generic).
SECURITY_WORDS = re.compile(
    r"overflow|underflow|leak|null|crash|bound|uninit|use.after|race|cve|vulnerab|integer|double.free|"
    r"out.of|buffer|segfault|corrupt|invalid|oob|unsafe|denial|off.by.one|memory|sanit|validat", re.I)
REVIEWERS = {"sim_a": "sim-reviewer-A", "sim_b": "sim-reviewer-B"}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def payload_hash(pair: dict) -> str:
    payload = {k: v for k, v in pair.items() if k not in ("reviews", "accepted")}
    return sha(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def function_name(tokens):
    for i in range(len(tokens) - 1):
        if tokens[i + 1] == "(" and is_ident(tokens[i]):
            return tokens[i]
    return None


def load_bank(dataset):
    rows = {}
    with (GRACE / f"output/local_full/donor_bank/{dataset}_new_bank.jsonl").open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            rows[d["id"]] = d
    return rows


def review_sim_a(pair, before, after):
    ta, tb = tokenize(before), tokenize(after)
    ratio = SequenceMatcher(None, ta, tb, autojunk=False).ratio()
    same_name = function_name(ta) == function_name(tb) and function_name(ta) is not None
    try:
        kd = build_key_difference(before, after, (pair["source"] or {}).get("commit_subject"))
        quotes_real = kd["text"] == pair["key_difference"]["text"]
    except ValueError:
        quotes_real = False
    n_edits = pair["key_difference"]["n_edits"]
    ok_min = ratio >= 0.85 and n_edits <= 6
    checks = {"same_function_verified": bool(same_name and ratio >= 0.6), "minimal_pair": bool(ok_min),
              "explanation_supported": bool(quotes_real), "token_similarity": round(ratio, 4), "n_edits": n_edits}
    approve = checks["same_function_verified"] and ok_min and quotes_real
    notes = [] if approve else [k for k in ("same_function_verified", "minimal_pair", "explanation_supported")
                                if not checks[k]]
    return approve, checks, ("rejected: " + ", ".join(notes)) if notes else "same function, minimal edit"


def review_sim_b(pair, before, after):
    kd = pair["key_difference"]
    kinds = kd["kinds"]
    main = kd["main_kind"]
    ta, tb = tokenize(before), tokenize(after)
    guard_removed = False
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        if tag in ("delete", "replace") and "if" in ta[i1:i2] and "if" not in tb[j1:j2]:
            guard_removed = True
    subject = (pair["source"] or {}).get("commit_subject") or ""
    devign = pair["evidence_level"] == "patch_reconstructed"
    strong = bool(main in STRONG_KINDS or (set(kinds) & STRONG_KINDS))
    cosmetic_only = all(k in COSMETIC for k in kinds)
    word_ok = bool(SECURITY_WORDS.search(subject)) if devign else False
    # A pair needs a recognisable security-fix class in the edit script. Ambiguous classes (argument, call,
    # variable, statement changes) are accepted only when the fix commit's message names a weakness.
    security_ok = (not cosmetic_only) and (strong or (word_ok and bool(set(kinds) & WEAK_KINDS)))
    approve = security_ok and not guard_removed
    checks = {"security_fix_verified": bool(approve),
              "source_revisions_verified": bool(devign),   # ReVeal has no commit: not verifiable
              "guard_removed": guard_removed, "cosmetic_only": cosmetic_only, "evidence_level": pair["evidence_level"],
              "commit_message_supports": word_ok}
    reason = "ok" if approve else ("guard removed" if guard_removed else "cosmetic or non-security change")
    return approve, checks, reason


def run(dataset: str) -> dict:
    bank = load_bank(dataset)
    pairs = [json.loads(l) for l in (PAIRS / f"{dataset}_pairs.jsonl").open(encoding="utf-8")]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    reviewed, accepted = [], []
    stats = Counter()
    seen_patched = set()
    for p in pairs:
        before, after = bank[p["vulnerable_id"]]["func"], bank[p["patched_id"]]["func"]
        ph = payload_hash(p)
        ok_a, chk_a, note_a = review_sim_a(p, before, after)
        ok_b, chk_b, note_b = review_sim_b(p, before, after)
        # diversity: one pair per non-vulnerable counterpart
        dup = p["patched_id"] in seen_patched
        p["reviews"] = [
            {"reviewer": REVIEWERS["sim_a"], "simulated_by_ai": True, "reviewed_at": now,
             "decision": "approve" if ok_a else "reject", "payload_sha256": ph, "checks": chk_a, "notes": note_a,
             "same_function_verified": chk_a["same_function_verified"], "explanation_supported": chk_a["explanation_supported"],
             "security_fix_verified": False, "source_revisions_verified": False},
            {"reviewer": REVIEWERS["sim_b"], "simulated_by_ai": True, "reviewed_at": now,
             "decision": "approve" if ok_b else "reject", "payload_sha256": ph, "checks": chk_b, "notes": note_b,
             "same_function_verified": False, "explanation_supported": False,
             "security_fix_verified": chk_b["security_fix_verified"],
             "source_revisions_verified": chk_b["source_revisions_verified"]},
        ]
        ok = ok_a and ok_b and not dup
        p["accepted"] = ok
        stats["pairs"] += 1
        stats["sim_a_approve"] += ok_a
        stats["sim_b_approve"] += ok_b
        stats["both_approve"] += ok_a and ok_b
        stats["accepted"] += ok
        stats["dup_patched"] += dup and ok_a and ok_b
        if ok:
            seen_patched.add(p["patched_id"])
            accepted.append(p)
        reviewed.append(p)
    POOL.mkdir(parents=True, exist_ok=True)
    with (POOL / f"reviewed_{dataset}.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for p in reviewed:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    with (POOL / f"accepted_{dataset}.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for p in accepted:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    stats["accept_rate"] = round(stats["accepted"] / max(1, stats["pairs"]), 4)
    stats["accepted_kinds"] = dict(Counter(p["key_difference"]["main_kind"] for p in accepted).most_common(10))
    return dict(stats)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", choices=("devign", "reveal"))
    a = ap.parse_args()
    print(json.dumps({a.dataset: run(a.dataset)}, indent=1, ensure_ascii=False))
