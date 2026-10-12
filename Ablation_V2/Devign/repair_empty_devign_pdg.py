"""Retry Joern only for canonical Devign test records whose reused V3 PDG is empty.

This is an additive repair pass. It never mutates the V3 CPG/PDG bundle nor the
already parsed Ablation V2 graphs. Results are written under repair_joern_v2.
Run it from WSL/Linux because the configured Joern binaries are Linux executables.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


ROOT = Path('/mnt/c/MY-FILES/LAB-THAY-THO')
GRAD = ROOT / 'Graduation-Project'
CURRENT_GRAPHS = GRAD / 'Ablation_V2/Devign/Code-CPG/devign_test_reextracted/graphs.jsonl'
TARGETS = GRAD / 'GRACE_V3_EnhancedV1_Contracted/[src]/01_target_manifest/output/v3_devign_test_full/targets.jsonl'
REPAIR_ROOT = GRAD / 'Ablation_V2/Devign/Code-CPG/devign_test_reextracted/repair_joern_v2'
JOERN_HOME = Path(os.environ.get('JOERN_HOME', '/home/yungn/tools/joern/y/joern-cli'))
WORKERS = 10
TIMEOUT_SECONDS = 180


def read_jsonl(path: Path):
    with path.open(encoding='utf-8') as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def card_for(record_id: str) -> Path:
    return REPAIR_ROOT / 'cpg' / hashlib.sha256(record_id.encode()).hexdigest()[:24]


def repair_one(target: dict) -> dict:
    record_id = target['record_id']
    card = card_for(record_id)
    card.mkdir(parents=True, exist_ok=True)
    source = card / 'target.c'
    cpg = card / 'target.bin'
    pdg = card / 'pdg'
    source.write_text(target['code'], encoding='utf-8')
    row = {
        'record_id': record_id,
        'code_sha256': target['code_sha256'],
        'source': str(source),
        'cpg': str(cpg),
        'pdg': str(pdg),
        'repair_status': 'failed',
    }
    try:
        parsed = subprocess.run(
            [str(JOERN_HOME / 'joern-parse'), str(source), '--output', str(cpg)],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
        )
        parse_log = (parsed.stdout or '') + '\n' + (parsed.stderr or '')
        if parsed.returncode != 0 or 'Unknown option' in parse_log or not cpg.is_file():
            row['error'] = parse_log[-3000:]
            return row
        exported = subprocess.run(
            [str(JOERN_HOME / 'joern-export'), '--repr', 'pdg', '--out', str(pdg), str(cpg)],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
        )
        export_log = (exported.stdout or '') + '\n' + (exported.stderr or '')
        dot_files = sorted(pdg.glob('*.dot')) if pdg.is_dir() else []
        row.update({
            'target_bin_bytes': cpg.stat().st_size if cpg.is_file() else 0,
            'dot_count': len(dot_files),
            'dot_bytes': sum(dot.stat().st_size for dot in dot_files),
        })
        if exported.returncode == 0 and 'Unknown option' not in export_log and dot_files:
            row['repair_status'] = 'joern_exported_pending_dot_parse'
        else:
            row['error'] = export_log[-3000:] or 'joern-export created no PDG DOT files'
    except subprocess.TimeoutExpired:
        row['error'] = f'timeout_after_{TIMEOUT_SECONDS}s'
    except Exception as exc:
        row['error'] = repr(exc)
    return row


def main() -> None:
    assert (JOERN_HOME / 'joern-parse').is_file(), f'Missing joern-parse: {JOERN_HOME}'
    assert (JOERN_HOME / 'joern-export').is_file(), f'Missing joern-export: {JOERN_HOME}'
    target_by_id = {row['record_id']: row for row in read_jsonl(TARGETS)}
    empty_ids = [
        row['record_id'] for row in read_jsonl(CURRENT_GRAPHS)
        if row.get('graph_status') == 'joern_exported_empty'
    ]
    repair_targets = [target_by_id[record_id] for record_id in empty_ids]
    assert len(repair_targets) == len(empty_ids) == 120, len(repair_targets)
    REPAIR_ROOT.mkdir(parents=True, exist_ok=True)
    rows = []
    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        futures = [executor.submit(repair_one, target) for target in repair_targets]
        for completed, future in enumerate(as_completed(futures), 1):
            rows.append(future.result())
            if completed % 10 == 0 or completed == len(futures):
                print(f'Repair progress: {completed}/{len(futures)}', flush=True)
    rows.sort(key=lambda row: row['record_id'])
    output = REPAIR_ROOT / 'repair_runs.jsonl'
    with output.open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + '\n')
    counts = {}
    for row in rows:
        counts[row['repair_status']] = counts.get(row['repair_status'], 0) + 1
    manifest = {
        'repair_scope': 'only_prior_joern_exported_empty_records',
        'input_empty_count': len(repair_targets),
        'joern_home': str(JOERN_HOME),
        'workers': WORKERS,
        'timeout_seconds': TIMEOUT_SECONDS,
        'status_counts': counts,
        'repair_runs': str(output),
    }
    (REPAIR_ROOT / 'repair_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
