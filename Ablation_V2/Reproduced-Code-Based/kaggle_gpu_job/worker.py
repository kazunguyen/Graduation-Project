"""Standalone Kaggle worker. Pinned inputs are injected by the notebook builder."""
from pathlib import Path
import gc, hashlib, importlib.metadata, json, os, shutil, sys, time, zipfile
import numpy as np
from reproduction_pipeline import Pipeline, Config, digest, fingerprint, identity, file_hash, write_json, write_jsonl


def canonical_rows(path, dataset, split):
    import pyarrow.parquet as pq
    columns = ['func', 'id'] if dataset == 'devign' else ['functionSource', 'hash']
    result = []
    for batch in pq.ParquetFile(path).iter_batches(batch_size=64, columns=columns, use_threads=False):
        for raw in batch.to_pylist():
            i = len(result)
            code = str(raw[columns[0]])
            sid = str(raw['id']) if dataset == 'devign' else str(raw['hash']) + '#' + str(i)
            result.append(dict(record_id=f'{dataset}:{split}:{sid}', code_sha256=digest(code), code=code))
    if len({r['record_id'] for r in result}) != len(result):
        raise ValueError('Duplicate canonical IDs')
    return result


def vector_spec(rows, checkpoint):
    return dict(rows=identity(rows), checkpoint=checkpoint, architecture='T5Encoder',
                pooling='masked_mean', max_length=512, seed=42)


def array_hash(v, count):
    h = hashlib.sha256()
    for start in range(0, count, 1024):
        h.update(v[start:min(start + 1024, count)].tobytes(order='C'))
    return h.hexdigest()


class Job:
    def __init__(self, pinned, output, batch_size=16, checkpoint_batches=50, resume_from=None):
        import torch
        if batch_size < 1 or checkpoint_batches < 1:
            raise ValueError('Batch size and checkpoint interval must be positive')
        if not torch.cuda.is_available():
            raise RuntimeError('Enable Kaggle GPU before starting')
        self.pin = pinned
        self.out = Path(output)
        self.cache = self.out / 'shared_cache'
        self.downloads = self.out.parent / 'downloads'
        self.downloads.mkdir(parents=True, exist_ok=True)
        self.out.mkdir(parents=True, exist_ok=True)
        self.batch_size = batch_size
        self.checkpoint_batches = checkpoint_batches
        self.encoder = self.tokenizer = None
        self.runtime = {p: importlib.metadata.version(p) for p in
                        ('numpy', 'torch', 'transformers', 'scikit-learn', 'pyarrow', 'scipy')}
        if resume_from:
            source = Path(resume_from)
            if not source.is_dir():
                raise FileNotFoundError(source)
            # Accept a previously saved Kaggle output directory, not an untrusted archive.
            for sub in ('shared_cache', 'checkpoints'):
                if (source / sub).is_dir():
                    if (source / sub).resolve() == (self.out / sub).resolve():
                        raise ValueError('Resume source must differ from output directory')
                    shutil.copytree(source / sub, self.out / sub, dirs_exist_ok=True)
        self.inventory = {}
        write_json(self.out / 'pinned_manifest.json', pinned)
        self.inventory['pinned_manifest.json'] = file_hash(self.out / 'pinned_manifest.json')
        self.status = dict(schema='grace_kaggle_gpu_v1', status='running', started_at=time.time(),
                           contract_sha256=pinned['contract_sha256'],
                           dataset_manifest_sha256=pinned['dataset_manifest_sha256'],
                           source_pipeline_sha256=pinned['source_pipeline_sha256'],
                           worker_sha256=pinned['worker_sha256'], gpu=torch.cuda.get_device_name(0),
                           checkpoint_revision=pinned['checkpoint_revision'], runtime=self.runtime,
                           datasets={}, projections={}, configuration={})
        self.save()

    def save(self):
        write_json(self.out / 'status.json', self.status)

    def download_model(self):
        from huggingface_hub import hf_hub_download
        model = self.downloads / 'model'
        model.mkdir(exist_ok=True)
        self.checkpoint = self.pin['checkpoint']
        for name, expected in self.checkpoint.items():
            source = hf_hub_download('Salesforce/codet5-base', name,
                                    revision=self.pin['checkpoint_revision'])
            if file_hash(Path(source)) != expected:
                raise ValueError('Pinned model bytes mismatch: ' + name)
            shutil.copyfile(source, model / name)
        self.model_dir = model

    def rows(self, dataset):
        from huggingface_hub import hf_hub_download
        result = {}
        source = self.pin['sources'][dataset]
        for entry in self.pin['dataset_manifest']['files']:
            if entry['dataset'] != dataset:
                continue
            split = entry['split']
            # Download the exact Parquet file at the contract commit. No load_dataset/main/resplit.
            filename = 'data/' + Path(entry['path']).name
            path = Path(hf_hub_download(source['repo'], filename, repo_type='dataset',
                                       revision=source['revision']))
            if path.stat().st_size != entry['bytes'] or file_hash(path) != entry['sha256']:
                raise ValueError('Pinned dataset bytes mismatch: ' + dataset + '/' + split)
            rows = canonical_rows(path, dataset, split)
            if len(rows) != entry['rows']:
                raise ValueError('Full split row count mismatch')
            if dataset == 'devign' and split == 'validation' and identity(rows) != self.pin['full_devign_validation_identity']:
                raise ValueError('Full Devign validation identity mismatch')
            expected = self.pin['cohorts'][dataset][split]
            if not (dataset == 'devign' and split == 'validation') and identity(rows) != expected['identity']:
                raise ValueError('Canonical full cohort mismatch')
            result[split] = rows
            self.status['datasets'].setdefault(dataset, {})[split] = dict(
                count=len(rows), identity=identity(rows), parquet_sha256=entry['sha256'], full_source_split=True)
            print('VERIFIED FULL', dataset, split, len(rows), flush=True)
        if dataset == 'devign':
            lookup = {r['record_id']: r for r in result['validation']}
            frozen = []
            for rid, sha in self.pin['devign_validation_frozen']:
                row = lookup[rid]
                if row['code_sha256'] != sha:
                    raise ValueError('Frozen validation code mismatch')
                frozen.append(row)
            if identity(frozen) != self.pin['cohorts']['devign']['validation']['identity']:
                raise ValueError('Frozen validation identity mismatch')
            result['validation_frozen_2604'] = frozen
            self.status['datasets'][dataset]['validation_frozen_2604'] = dict(
                count=len(frozen), identity=identity(frozen), full_source_split=False,
                reason='Existing Full/GEPA validation cohort; full 2732 split is also exported')
        self.save()
        return result

    def load_encoder(self):
        import inspect, torch
        from transformers import AutoModelForSeq2SeqLM, RobertaTokenizer
        if not torch.cuda.is_available():
            raise RuntimeError('Enable a Kaggle GPU accelerator. CPU fallback is disabled.')
        torch.manual_seed(42)
        np.random.seed(42)
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False
        torch.set_default_dtype(torch.float32)
        torch.set_num_threads(4)
        self.status['gpu'] = torch.cuda.get_device_name(0)
        self.status['gpu_count'] = torch.cuda.device_count()
        kwargs = {'vocab': str(self.model_dir / 'vocab.json'), 'merges': str(self.model_dir / 'merges.txt')}
        if 'vocab' not in inspect.signature(RobertaTokenizer.__init__).parameters:
            kwargs = {'vocab_file': kwargs['vocab'], 'merges_file': kwargs['merges']}
        self.tokenizer = RobertaTokenizer(**kwargs)
        model, loading = AutoModelForSeq2SeqLM.from_pretrained(
            self.model_dir, local_files_only=True, output_loading_info=True, dtype=torch.float32)
        if model.config.model_type != 't5' or any(
                k.startswith(('encoder.', 'shared.')) for k in loading.get('missing_keys', [])):
            raise ValueError('CodeT5 encoder weights incomplete')
        self.encoder = model.get_encoder().eval()
        del model
        gc.collect()
        self.encoder.to('cuda:0')
        self.save()

    def register(self, rows, role, dataset, path):
        for p in (path, path.with_suffix('.json'), path.with_suffix('.index.jsonl')):
            self.inventory[str(p.relative_to(self.out))] = file_hash(p)
        self.status['datasets'][dataset][role]['cache_key'] = path.stem
        self.save()

    def validate_cache(self, path, rows):
        spec = vector_spec(rows, self.checkpoint)
        meta = json.loads(path.with_suffix('.json').read_text())
        if meta['spec'] != spec or meta['sha256'] != file_hash(path) or meta['device'] != 'cuda':
            raise ValueError('Existing cache bytes/provenance mismatch')
        v = np.load(path, mmap_mode='r', allow_pickle=False)
        if v.shape != (len(rows), 768) or v.dtype != np.float32:
            raise ValueError('Existing vector shape/dtype mismatch')
        with path.with_suffix('.index.jsonl').open() as f:
            for row in rows:
                line = f.readline()
                if not line or json.loads(line) != {k: row[k] for k in ('record_id', 'code_sha256')}:
                    raise ValueError('Existing vector index mismatch')
            if f.read().strip():
                raise ValueError('Extra vector index rows')
        for start in range(0, len(rows), 1024):
            if not np.isfinite(v[start:start + 1024]).all():
                raise ValueError('Nonfinite vectors')
        return v

    def publish(self, path, rows):
        write_json(path.with_suffix('.json'), dict(spec=vector_spec(rows, self.checkpoint),
                   sha256=file_hash(path), shape=[len(rows), 768], model_dir=str(self.model_dir),
                   device='cuda', runtime=self.runtime, encoder_source_sha256=self.pin['source_pipeline_sha256']))
        write_jsonl(path.with_suffix('.index.jsonl'),
                    [{k: r[k] for k in ('record_id', 'code_sha256')} for r in rows])

    def encode(self, rows, dataset, role):
        import torch
        spec = vector_spec(rows, self.checkpoint)
        path = self.cache / 'codet5' / (fingerprint(spec) + '.npy')
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix('.partial.npy')
        progress = self.out / 'checkpoints' / (path.stem + '.json')
        if path.exists() and path.with_suffix('.json').exists():
            v = self.validate_cache(path, rows)
            self.register(rows, role, dataset, path)
            print('REUSE', dataset, role, len(rows), flush=True)
            return v
        start = 0
        if progress.exists() and partial.exists():
            state = json.loads(progress.read_text())
            if state['spec'] != spec or state['runtime'] != self.runtime or state['gpu'] != torch.cuda.get_device_name(0):
                raise ValueError('Partial checkpoint spec/runtime mismatch')
            start = state['completed_rows']
            if not 0 <= start <= len(rows):
                raise ValueError('Partial checkpoint row count invalid')
            v = np.load(partial, mmap_mode='r+', allow_pickle=False)
            if v.shape != (len(rows), 768) or v.dtype != np.float32 or not np.isfinite(v[:start]).all():
                raise ValueError('Invalid partial matrix')
            if array_hash(v, start) != state['completed_sha256']:
                raise ValueError('Completed checkpoint prefix corrupted')
        else:
            v = np.lib.format.open_memmap(partial, mode='w+', dtype='float32', shape=(len(rows), 768))
        if self.encoder is None:
            self.load_encoder()
        batch_size = self.batch_size
        batch_number = 0
        began = time.monotonic()
        initial = start
        while start < len(rows):
            end = min(start + batch_size, len(rows))
            inputs = hidden = mask = vectors = None
            try:
                inputs = self.tokenizer([r['code'] for r in rows[start:end]], padding=True,
                                        truncation=True, max_length=512, return_tensors='pt').to('cuda:0')
                with torch.inference_mode():
                    hidden = self.encoder(**inputs).last_hidden_state
                    mask = inputs['attention_mask'].unsqueeze(-1).to(hidden.dtype)
                    vectors = ((hidden * mask).sum(1) / mask.sum(1).clamp(min=1)).cpu().numpy()
                if vectors.dtype != np.float32 or not np.isfinite(vectors).all():
                    raise ValueError('Invalid GPU output')
                v[start:end] = vectors
                del inputs, hidden, mask, vectors
            except torch.OutOfMemoryError:
                inputs = hidden = mask = vectors = None
                gc.collect()
                torch.cuda.empty_cache()
                if batch_size == 1:
                    raise
                batch_size = max(1, batch_size // 2)
                print('CUDA OOM: retry same rows with batch', batch_size, flush=True)
                continue
            start = end
            batch_number += 1
            if batch_number % self.checkpoint_batches == 0 or start == len(rows):
                v.flush()
                write_json(progress, dict(spec=spec, completed_rows=start, completed_sha256=array_hash(v, start),
                                         batch_size=batch_size, runtime=self.runtime, gpu=torch.cuda.get_device_name(0)))
                rate = (start - initial) / max(time.monotonic() - began, 1e-6)
                print(f'CodeT5 {dataset}/{role}: {start}/{len(rows)}, {rate:.2f} rows/s', flush=True)
        v.flush()
        del v
        partial.replace(path)
        self.publish(path, rows)
        progress.unlink(missing_ok=True)
        v = self.validate_cache(path, rows)
        self.register(rows, role, dataset, path)
        return v

    def subset(self, source_rows, source_vectors, rows, dataset, role):
        path = self.cache / 'codet5' / (fingerprint(vector_spec(rows, self.checkpoint)) + '.npy')
        if not (path.exists() and path.with_suffix('.json').exists()):
            lookup = {r['record_id']: i for i, r in enumerate(source_rows)}
            temporary = path.with_suffix('.partial.npy')
            v = np.lib.format.open_memmap(temporary, mode='w+', dtype='float32', shape=(len(rows), 768))
            for start in range(0, len(rows), 1024):
                v[start:start + 1024] = source_vectors[[lookup[r['record_id']] for r in rows[start:start + 1024]]]
            v.flush()
            del v
            temporary.replace(path)
            self.publish(path, rows)
        v = self.validate_cache(path, rows)
        self.register(rows, role, dataset, path)
        return v

    def projections(self, dataset, rows, embeddings, roles):
        # Reuse the exact repository implementation and its fingerprint. GPU t-SNE
        # is a different baseline; do not substitute cuML/openTSNE here.
        for role in roles:
            targets = rows[role]
            vectors = np.vstack((embeddings['train'], embeddings[role]))
            for variant in ('code', 'paper'):
                pipe = Pipeline.__new__(Pipeline)
                pipe.cfg = Config(variant=variant, dataset=dataset, split='test' if role == 'test' else 'validation')
                pipe.cache = self.cache
                pipe.output = self.out / 'scratch' / dataset / role / variant
                print('PROJECTION', dataset, role, variant, 'exact NumPy/sklearn CPU', flush=True)
                pipe.semantic_candidates(vectors, targets, rows['train'], [])
                spec = dict(variant=variant, vectors_sha256=digest(vectors.tobytes()), train_count=len(rows['train']),
                            whitening_dim=256, tsne_dim=2, tsne_perplexity=30.0, tsne_iterations=1000, seed=42)
                p = self.cache / 'projections' / (fingerprint(spec) + '.npy')
                for f in (p, p.with_suffix('.json')):
                    self.inventory[str(f.relative_to(self.out))] = file_hash(f)
                self.status['projections'][f'{dataset}/{role}/{variant}'] = dict(
                    key=p.stem, spec=spec, target_identity=identity(targets), train_identity=identity(rows['train']),
                    backend='numpy/sklearn_cpu', runtime=self.runtime)
                self.save()
            del vectors
            gc.collect()

    def run(self, datasets=('devign', 'reveal'), project=True, projection_roles=('test', 'validation')):
        if not datasets or len(set(datasets)) != len(datasets) or set(datasets) - {'devign', 'reveal'}:
            raise ValueError('Choose Devign and/or ReVeal exactly once')
        if not projection_roles or set(projection_roles) - {'test', 'validation'}:
            raise ValueError('Projection roles must be test/validation')
        self.status['configuration'] = dict(datasets=list(datasets), batch_size=self.batch_size,
            precision='float32', max_length=512, pooling='masked_mean', seed=42,
            projection_roles=list(projection_roles), run_projections=project)
        try:
            self.download_model()
            for dataset in datasets:
                rows = self.rows(dataset)
                embeddings = {}
                for role in ('train', 'test', 'validation'):
                    embeddings[role] = self.encode(rows[role], dataset, role)
                if dataset == 'devign':
                    embeddings['validation_frozen_2604'] = self.subset(
                        rows['validation'], embeddings['validation'], rows['validation_frozen_2604'],
                        dataset, 'validation_frozen_2604')
                # Release GPU model during CPU projections. One GPU is enough; no duplicate train pools.
                self.encoder = self.tokenizer = None
                gc.collect()
                import torch
                torch.cuda.empty_cache()
                if project:
                    roles = list(projection_roles)
                    if dataset == 'devign' and 'validation' in roles:
                        roles.append('validation_frozen_2604')
                    self.projections(dataset, rows, embeddings, roles)
                del rows, embeddings
                gc.collect()
                self.archive(dataset)
            self.status.update(status='complete', completed_at=time.time(), files=self.inventory)
            self.save()
            self.archive('all')
        except BaseException as exc:
            self.status.update(status='failed', error_type=type(exc).__name__, error=str(exc))
            self.save()
            raise

    def archive(self, name):
        # Per-dataset milestone archives remain available if a later dataset fails.
        self.status['files'] = self.inventory
        self.save()
        destination = self.out.parent / f'grace_kaggle_{name}.zip'
        temporary = destination.with_suffix('.tmp')
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            snapshot = dict(self.status)
            if name != 'all':
                snapshot.update(status='milestone_complete', completed_dataset=name)
            z.writestr('status.json', json.dumps(snapshot, ensure_ascii=False, indent=2))
            for relative in sorted(self.inventory):
                z.write(self.out / relative, relative)
        temporary.replace(destination)
        write_json(destination.with_suffix('.json'), dict(sha256=file_hash(destination), bytes=destination.stat().st_size))
        print('EXPORTED', destination, flush=True)
