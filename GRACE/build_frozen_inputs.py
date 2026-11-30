"""Build the frozen label table `inputs.parquet` from the research freeze (Part I, step 2).

One row per validation/test function of Devign and ReVeal, with the columns every label-dependent step reads:

    id, dataset, split, target_label, group_id

`target_label` is the freeze label; `group_id` is the grouping unit of the grouped CV and the group bootstrap
(Devign: commit_id; ReVeal: source_id). The table contains test labels, so it stays local (GRACE/output/ is not tracked).

Run from the repository root, after GRACE/freeze_research_data.py:

    python GRACE/build_frozen_inputs.py
    python GRACE/build_frozen_inputs.py --freeze-dir GRACE/output/research_freeze_20261101 \
        --output GRACE/output/frozen_inputs/inputs.parquet

If the output already exists it is not touched: the script compares the five columns and reports whether they match
(exit code 0 on a match, 1 otherwise). Use --replace to overwrite.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parents[1]
DATASETS = ("devign", "reveal")
SPLITS = ("validation", "test")
GROUP_FIELD = {"devign": "commit_id", "reveal": "source_id"}
EXPECTED = {("devign", "validation"): 2732, ("devign", "test"): 2732,
            ("reveal", "validation"): 2273, ("reveal", "test"): 2274}
COLUMNS = ("id", "dataset", "split", "target_label", "group_id")


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def build(freeze_dir: Path) -> dict[str, list]:
    rows = {name: [] for name in COLUMNS}
    for ds in DATASETS:
        for split in SPLITS:
            raw = read_jsonl(freeze_dir / ds / f"{split}_raw.jsonl")
            manifest = {r["id"]: r for r in read_jsonl(freeze_dir / ds / f"{split}_manifest.jsonl")}
            if len(raw) != EXPECTED[(ds, split)]:
                raise ValueError(f"{ds}/{split}: {len(raw)} rows, expected {EXPECTED[(ds, split)]}")
            for r in raw:
                label, group = int(r["target"]), r.get(GROUP_FIELD[ds])
                if label not in (0, 1) or group in (None, ""):
                    raise ValueError(f"{r['id']}: invalid label or missing {GROUP_FIELD[ds]}")
                if int(manifest[r["id"]]["label"]) != label:
                    raise ValueError(f"{r['id']}: raw target and manifest label differ")
                for name, value in zip(COLUMNS, (r["id"], ds, split, label, str(group))):
                    rows[name].append(value)
    if len(set(rows["id"])) != len(rows["id"]):
        raise ValueError("duplicate ids in the freeze")
    return rows


def as_table(rows: dict[str, list]) -> pa.Table:
    return pa.table({"id": pa.array(rows["id"], pa.string()), "dataset": pa.array(rows["dataset"], pa.string()),
                     "split": pa.array(rows["split"], pa.string()),
                     "target_label": pa.array(rows["target_label"], pa.int64()),
                     "group_id": pa.array(rows["group_id"], pa.string())})


def same_columns(existing: Path, table: pa.Table) -> list[str]:
    """Names of the five columns whose values differ between the existing file and the freshly built table."""
    old = pq.read_table(existing, columns=list(COLUMNS)).to_pandas().set_index("id").sort_index()
    new = table.to_pandas().set_index("id").sort_index()
    if list(old.index) != list(new.index):
        return ["id"]
    return [c for c in COLUMNS[1:] if not (old[c].astype(str).to_numpy() == new[c].astype(str).to_numpy()).all()]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--freeze-dir", type=Path, default=REPO / "GRACE" / "output" / "research_freeze_20261101")
    ap.add_argument("--output", type=Path, default=REPO / "GRACE" / "output" / "frozen_inputs" / "inputs.parquet")
    ap.add_argument("--replace", action="store_true", help="overwrite an existing output")
    args = ap.parse_args()
    table = as_table(build(args.freeze_dir.resolve()))
    out = args.output.resolve()
    if out.exists() and not args.replace:
        diff = same_columns(out, table)
        print(f"{out} exists; not overwritten. Columns differing from the freeze: {diff or 'none'}")
        return 1 if diff else 0
    out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, out)
    print(f"Wrote {out}: {table.num_rows} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
