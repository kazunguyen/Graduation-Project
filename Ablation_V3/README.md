# Ablation_V3: semantic encoder replacement

The four notebooks cover Devign/ReVeal and all-on/all-off arms. Each notebook evaluates both BAAI/bge-code-v1 and Salesforce/codet5-base sequentially.

## Hugging Face source data

The training Parquet is fetched directly from the public dataset repository and revision pinned in `Graduation-Project/STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`:

- Devign: `DetectVul/devign` at `db50acfa25d02fe99e9d50064b613fae3e934b11`.
- ReVeal: `claudios/ReVeal` at `71f62e1e6e2053173e7de31a342d2c38b3fe2dcc`.

The filename and expected SHA-256 come from the checked-in dataset manifest. The loader rejects the file if its hash differs. These repositories are public, so an HF token is optional for the source datasets. BGE and CodeT5 weights are also fetched from Hugging Face on first use. The Kaggle bootstrap pins Transformers 4.49.0 because the BGE tokenizer code is built against that Transformers API.

The source datasets do not contain this project's frozen target manifests, sealed-label files, extracted CPG/GraphVerb artifacts, GEPA instruction artifacts, or V3/V2 runtime source. Package those supporting files from the project checkout:

```bash
python Graduation-Project/Ablation_V3/package_kaggle_bundle.py
```

This creates `Graduation-Project/Ablation_V3/dist/ablation_v3_kaggle_bundle_v3.zip`. Upload that ZIP as a Kaggle Dataset and attach it as an input to each notebook. Kaggle automatically extracts uploaded ZIPs; the notebook supports both the ZIP file and Kaggle’s extracted `bundle_manifest.json` + `workspace/` layout. Alternatively, upload the ZIP to a Hugging Face dataset repo and add its ID as the Kaggle Secret `ABLATION_V3_ARTIFACTS_REPO_ID`; the notebook downloads it when no Kaggle input ZIP is attached. This is only the project's generated supporting artifacts, not a replacement for the public Devign/ReVeal source datasets. The bundle includes frozen test labels; keep the Kaggle Dataset/HF repo private if you want to avoid disclosing evaluation artifacts.

## Kaggle setup

1. Enable Internet and a GPU accelerator in Kaggle Notebook settings.
2. Attach the supporting-artifact Dataset containing a v1/v2/v3 bundle (ZIP or Kaggle-extracted files), or set `ABLATION_V3_ARTIFACTS_REPO_ID` if you store the ZIP on Hugging Face. The Dataset name and ZIP filename do not control discovery.
3. Add Kaggle Secrets named `VERTEX_PROJECT`, `VERTEX_LOCATION`, and `GCP_SERVICE_ACCOUNT_JSON` for Vertex AI inference. The last secret is the service-account JSON text. `HF_TOKEN` is optional for the public data/model repositories.
4. Run the notebook. It installs missing Python packages, validates the ZIP file manifest, downloads the pinned train split and both embedding models, then runs the selected dataset/arm.

By default, notebooks only prepare embeddings, retrieval, and prompts; they do not call Vertex AI. To enable inference deliberately, set `ABLATION_V3_RUN_INFERENCE=1` in the Kaggle session environment before running the bootstrap cell (or change `RUN_INFERENCE` to `True`). Keep `ALLOW_TEST_AFTER_FREEZE=1` unchanged only for the already-frozen test reruns represented by these notebooks.

The runner uses Kaggle's GPU when PyTorch reports enough free VRAM, otherwise it falls back to CPU if host RAM passes its preflight. BGE uses batch size 1 and FP16 on CUDA. Embeddings and semantic rankings are cached under the bundle workspace for reuse while the Kaggle session remains available. Kaggle sessions are ephemeral; save/download outputs from `/kaggle/working` before the session ends.

Completed retrieval/prompt artifacts are validated and reused before loading training data or either encoder when inference is disabled. To resume in a fresh notebook, keep the original artifact Dataset attached and add the previous notebook's saved Output as another Input. The runner discovers saved `Graduation-Project/Ablation_V3` directories, restores complete arms, and validates restored embedding/ranking caches for incomplete arms. See [RESUME_KAGGLE.md](RESUME_KAGGLE.md). A downloaded `.ipynb` contains logs and paths, not the external JSONL/NumPy files required for this recovery.

When inference is disabled, `evaluation` is `None`; the notebook summary handles this explicitly and reports no MCC or balanced accuracy. If an old session failed only while displaying that summary, `show_prepared_results.py` prints the existing results without rerunning the pipeline.

## Arms and interpretation

- **all_on** uses the selected semantic encoder in the current Full-cai-tien retriever: `0.55 * semantic + 0.30 * call-Jaccard + 0.15 * guard-Jaccard`, top-50 pool, two demonstrations per label with MMR, frozen GEPA instruction, GraphVerb sink slice, security CoT, and MCC evaluation.
- **all_off** keeps the selected encoder as the comparison variable, retrieves by semantic score only, and selects one top-1 demonstration. It disables stratification, MMR, GEPA, GraphVerb, graph slicing, and security CoT; raw CPG context and shared evaluation metrics remain.
- This remains an encoder comparison inside the current pipeline. It does not complete proposal2 C1's BM25 lexical/syntactic signals, Weighted RRF, or Qdrant.

Both arms use the existing frozen test cohorts, which have already been evaluated before; treat these as repeat/exploratory runs. Vertex inference makes external model requests and requires valid GCP permissions and Kaggle Internet access.

## Output paths

Outputs are written under:

```text
Graduation-Project/Ablation_V3/{Devign,Reveal}/outputs/{all_on,all_off}/{bge_code_v1,codet5_base}/test/
```

The BGE model is pinned to revision `bd67852057c5d7ddcc7b8234d9d6c410117ed851`. See the [official BGE-Code-v1 model card](https://huggingface.co/BAAI/bge-code-v1).

Bundle v3 includes both datasets’ legacy prompt files required by all-off, the retrieval schema correction, and preparation input checks before model loading. Updated notebooks also embed the current runtime code and legacy prompt files. They accept compatible older data bundles, verify the original file hashes, then install the notebook's verified runtime overlay. This repairs old runtime/prompt omissions without re-uploading unchanged frozen data. The loader follows linked Dataset directories under `/kaggle/input/datasets/<owner>/<slug>` and records the selected source/version in `/kaggle/working/ablation_v3_bundle/installed_runtime_manifest.json`. Existing embedding/ranking caches are preserved.

To regenerate standalone notebooks after changing runtime source, run `package_kaggle_bundle.py` followed by `refresh_kaggle_notebooks.py`. The refresh embeds `kaggle_bundle_loader.py` and runtime source from the verified v3 ZIP in all four notebooks. The exported Reveal failures used for diagnosis are preserved under `Reveal/diagnostics/`; updated notebooks have clean output cells.

If an old notebook session has already finished embeddings/retrieval and failed on the missing legacy prompt, paste the contents of `repair_kaggle_session_v3.py` into a new cell in that same session and execute it. Then rerun only the cell containing `results = run_notebook(...)`. The repair adds the exact legacy prompt files and repairs/reloads the old runner schema without deleting caches; it also sets `RUN_INFERENCE=False`. Rerunning an old bootstrap would copy the old runtime over the repair. For a fresh session, use the updated standalone notebook with the existing compatible data bundle.
