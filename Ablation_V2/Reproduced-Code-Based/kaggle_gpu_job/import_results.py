"""Run in WSL: verify a downloaded Kaggle archive, then publish shared caches."""
from pathlib import Path
import argparse, fcntl, hashlib, json, shutil, sys, tempfile, time, zipfile
import numpy as np

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent
ROOT = ENGINE.parents[2]
sys.path.insert(0, str(ENGINE))
from reproduction_pipeline import file_hash, fingerprint, identity, digest, write_json
from worker import canonical_rows, vector_spec, array_hash


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive', type=Path)
    p.add_argument('--verify-only', action='store_true')
    args = p.parse_args()
    archive = args.archive.resolve()
    sidecar = archive.with_suffix('.json')
    receipt = json.loads(sidecar.read_text())
    if receipt['sha256'] != file_hash(archive) or receipt['bytes'] != archive.stat().st_size:
        raise ValueError('Archive transfer checksum mismatch')
    pin = json.loads((HERE / 'pinned_manifest.json').read_text())
    contract = ROOT / 'Graduation-Project/STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml'
    dm = ROOT / 'Graduation-Project/Grace-with-filters-v2/[CONTRACT]/datasets/dataset_manifest.json'
    if file_hash(contract) != pin['contract_sha256'] or file_hash(dm) != pin['dataset_manifest_sha256']:
        raise ValueError('Local contract/dataset manifest changed; regenerate notebook and rerun')
    if file_hash(ENGINE / 'reproduction_pipeline.py') != pin['source_pipeline_sha256']:
        raise ValueError('Local engine differs from Kaggle export')
    if file_hash(HERE / 'worker.py') != pin['worker_sha256']:
        raise ValueError('Local Kaggle worker differs from pinned notebook')
    destination = ENGINE / 'shared_cache'
    destination.mkdir(exist_ok=True)
    report = dict(schema='grace_kaggle_import_v1', archive_sha256=receipt['sha256'], vectors=[], projections=[])
    with tempfile.TemporaryDirectory(prefix='grace-kaggle-') as temporary:
        unpack = Path(temporary)
        with zipfile.ZipFile(archive) as z:
            names = set()
            if sum(i.file_size for i in z.infolist()) > 3 * 1024**3:
                raise ValueError('Archive exceeds expected size bound')
            for entry in z.infolist():
                path = unpack / entry.filename
                if entry.filename in names or not path.resolve().is_relative_to(unpack.resolve()):
                    raise ValueError('Unsafe/duplicate archive path')
                names.add(entry.filename)
                if entry.filename not in ('status.json', 'pinned_manifest.json') and not entry.filename.startswith(('shared_cache/codet5/', 'shared_cache/projections/')):
                    raise ValueError('Unexpected archive member')
                if entry.is_dir() or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError('Only regular artifact files are allowed')
            z.extractall(unpack)
        state = json.loads((unpack / 'status.json').read_text())
        if state['schema'] != 'grace_kaggle_gpu_v1' or state['status'] not in ('complete', 'milestone_complete'):
            raise ValueError('Use a complete all/dataset milestone export')
        returned_pin = json.loads((unpack / 'pinned_manifest.json').read_text())
        if returned_pin != pin:
            raise ValueError('Kaggle pinned provenance differs from trusted local manifest')
        for key in ('contract_sha256', 'dataset_manifest_sha256', 'source_pipeline_sha256', 'worker_sha256', 'checkpoint_revision'):
            if state[key] != pin[key]:
                raise ValueError('Export provenance mismatch: ' + key)
        expected_names = {'status.json'} | set(state['files'])
        if names != expected_names:
            raise ValueError('Export inventory does not cover exactly archive members')
        for name, expected in state['files'].items():
            if file_hash(unpack / name) != expected:
                raise ValueError('Artifact checksum mismatch: ' + name)
        validated_files = set()
        for dataset, roles in state['datasets'].items():
            if dataset not in ('devign', 'reveal'):
                raise ValueError('Unknown dataset')
            expected_roles = {'train', 'test', 'validation'}
            if dataset == 'devign': expected_roles.add('validation_frozen_2604')
            if set(roles) != expected_roles:
                raise ValueError('Missing full split or frozen compatibility cohort')
            rows_by_role, matrices = {}, {}
            for split in ('train', 'test', 'validation'):
                entry = next(x for x in pin['dataset_manifest']['files'] if x['dataset'] == dataset and x['split'] == split)
                raw = dm.parent / entry['path']
                if file_hash(raw) != entry['sha256']:
                    raise ValueError('Local source dataset checksum mismatch')
                rows_by_role[split] = canonical_rows(raw, dataset, split)
                if len(rows_by_role[split]) != entry['rows']:
                    raise ValueError('Local dataset count mismatch')
            if dataset == 'devign':
                lookup = {r['record_id']: r for r in rows_by_role['validation']}
                rows_by_role['validation_frozen_2604'] = [lookup[rid] for rid, _ in pin['devign_validation_frozen']]
            for role, rows in rows_by_role.items():
                spec = vector_spec(rows, pin['checkpoint'])
                key = fingerprint(spec)
                path = unpack / 'shared_cache/codet5' / (key + '.npy')
                meta = json.loads(path.with_suffix('.json').read_text())
                if roles[role]['count'] != len(rows) or roles[role]['identity'] != identity(rows) or roles[role]['cache_key'] != key:
                    raise ValueError('Returned cohort mismatch')
                if meta['spec'] != spec or meta['sha256'] != file_hash(path) or meta['device'] != 'cuda':
                    raise ValueError('Vector provenance mismatch')
                v = np.load(path, mmap_mode='r', allow_pickle=False)
                if v.dtype != np.float32 or v.shape != (len(rows), 768):
                    raise ValueError('Vector dtype/shape mismatch')
                for start in range(0, len(v), 1024):
                    if not np.isfinite(v[start:start + 1024]).all(): raise ValueError('Nonfinite vectors')
                with path.with_suffix('.index.jsonl').open() as f:
                    for row in rows:
                        line = f.readline()
                        if not line or json.loads(line) != {k: row[k] for k in ('record_id', 'code_sha256')}:
                            raise ValueError('Ordered vector IDs/code hashes mismatch')
                    if f.read().strip(): raise ValueError('Extra vector indices')
                matrices[role] = v
                validated_files.update(str(f.relative_to(unpack)) for f in (path, path.with_suffix('.json'), path.with_suffix('.index.jsonl')))
                report['vectors'].append(dict(dataset=dataset, role=role, count=len(rows), key=key))
            for label, info in state['projections'].items():
                ds, role, variant = label.split('/')
                if ds != dataset: continue
                if role not in rows_by_role or role == 'train' or variant not in ('code', 'paper'):
                    raise ValueError('Invalid projection cohort/profile')
                h = hashlib.sha256()
                for matrix in (matrices['train'], matrices[role]):
                    for start in range(0, len(matrix), 1024): h.update(matrix[start:start + 1024].tobytes())
                spec = dict(variant=variant, vectors_sha256=h.hexdigest(), train_count=len(rows_by_role['train']),
                            whitening_dim=256, tsne_dim=2, tsne_perplexity=30.0, tsne_iterations=1000, seed=42)
                key = fingerprint(spec)
                path = unpack / 'shared_cache/projections' / (key + '.npy')
                meta = json.loads(path.with_suffix('.json').read_text())
                if info['spec'] != spec or info['key'] != key or meta['spec'] != spec or meta['sha256'] != file_hash(path):
                    raise ValueError('Projection spec/hash mismatch')
                if info['target_identity'] != identity(rows_by_role[role]) or info['train_identity'] != identity(rows_by_role['train']) or info['backend'] != 'numpy/sklearn_cpu':
                    raise ValueError('Projection lineage/backend mismatch')
                v = np.load(path, mmap_mode='r', allow_pickle=False)
                dim = 256 if variant == 'code' else 2
                if v.shape != (len(matrices['train']) + len(matrices[role]), dim) or not np.isfinite(v).all():
                    raise ValueError('Projection shape/values mismatch')
                validated_files.update(str(f.relative_to(unpack)) for f in (path, path.with_suffix('.json')))
                report['projections'].append(dict(dataset=dataset, role=role, variant=variant, key=key))
            del matrices, rows_by_role
        if validated_files | {'pinned_manifest.json'} != set(state['files']):
            raise ValueError('Unvalidated artifacts in inventory')
        report.update(status='verified_only' if args.verify_only else 'verified_and_imported', runtime=state['runtime'], verified_at=time.time())
        if not args.verify_only:
            with (destination / '.pipeline.lock').open('a+b') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                backup = HERE / 'imports' / str(time.time_ns())
                for relative in sorted(validated_files):
                    source = unpack / relative
                    target = destination / Path(relative).relative_to('shared_cache')
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.exists():
                        if file_hash(target) == file_hash(source): continue
                        prior = backup / target.relative_to(destination)
                        prior.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(target, prior)
                    staging = target.with_suffix(target.suffix + '.kaggle.tmp')
                    shutil.copyfile(source, staging)
                    staging.replace(target)
            report['cache_directory'] = str(destination)
            write_json(HERE / 'imports' / 'latest_import.json', report)
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
