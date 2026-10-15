# CodeT5 T4 embedding job

Authorized workflow: one GPU T4 VM, upload exact canonical inputs/local model, complete Devign and download/verify/import its caches before starting ReVeal, then remove the temporary VM and boot disk.

## Files and status

- `runtime/cloud_status.json`: local controller lifecycle and dataset phases.
- `runtime/controller.log`, `controller.err.log`: provisioning/SSH/upload/worker progress/cleanup.
- `runtime/payload/input_manifest.json`: ordered cohort identities, source parquet SHA-256, local model file SHA-256 and source engine SHA-256. Payload contains no credentials or target labels.
- `runtime/devign_import_report.json`, `reveal_import_report.json`: created only after verifying returned vectors and importing to the shared cache.
- Final cache: `../shared_cache/codet5/<spec_sha256>.npy`, `.json`, `.index.jsonl`; shared by Code/Paper. Each dataset produces train, test and validation caches; the full train encoding is reused for both query splits.

## Frozen encoding

Exact `Pipeline.encode` source is included in the payload. It uses the existing local CodeT5 checkpoint, masked mean, maximum 512 tokens, seed 42 and FP32. VM asserts CUDA/T4 and refuses CPU fallback. GPU batch size is 16. Runtime versions and GPU model are recorded; CPU and GPU floating-point results need not be bit-identical. Row order is verified against the canonical payload, not inferred from shape.

Devign counts: train 21854, validation 2604 (the existing cohort), test 2732. ReVeal counts: train 18187, validation 2273, test 2274. ReVeal record IDs preserve source hash plus canonical row index. Raw source parquet bytes are checked against the pinned dataset manifest before packaging; payload rows contain only record_id/code_sha256/code.

## VM and cost controls

Project `grace-enhanced`; n1-standard-4 plus one NVIDIA T4, 100 GB pd-balanced, pinned image `pytorch-2-9-cu129-ubuntu-2404-nvidia-580-v20261001`. VM has no service account or OAuth scopes; model/data transfer uses the user's authorized gcloud SSH connection. SSH keys are confined to ignored `runtime/ssh/` and never uploaded in the payload.

A 10800-second instance max-run-duration stops the VM if the local controller disappears. After both result sets are verified locally, the controller deletes only its own newly created VM and boot disk. On failure after creation, it stops that VM and retains the disk for recovery; retained disks still incur storage charges. Original local datasets/model/graph results are not deleted.

T4's listed GPU component price was USD 0.35/hour; CPU/RAM, disk and network are extra and region dependent. Pricing source: https://cloud.google.com/products/compute/gpus-pricing

Four us-central1 zones initially rejected T4 provisioning with ZONE_RESOURCE_POOL_EXHAUSTED. Their logs are kept in `runtime/attempt_us_central1*`. Current controller tries other verified T4 zones, one at a time. Quota availability does not guarantee physical GPU capacity.

## Recovery

Do not launch a second controller while the current PID/VM is live. First read cloud_status and compare with the actual Compute Engine instance. Downloaded archives stay under runtime/downloads and extracted files under runtime/downloaded. A failed local verification never deletes the remote disk. Existing local cache files with different bytes are backed up under runtime/prior_cache before replacement; identical files are reused. Partial `.npy` files are not final cache artifacts.

This job does not run Joern, retrieval reranking, LLM inference, or metric evaluation.

Recovery note: the first Bash setup failed because Windows writes converted LF back to CRLF. Both shell files were repaired with write_bytes and verified to contain no CR; controller now refuses CRLF shell files before any deployment. Stopping that VM released T4 capacity; the same VM was temporarily started without a GPU to prepare its Python environment. Real checkpoint/tokenizer loading passed on CPU (768 dimensions, float32, vocabulary 32100); no CPU embedding was generated. The environment reports Torch 2.9.1+cu129, CUDA runtime 12.9, Transformers 5.5.3, NumPy 2.5.2. `cloud_job.py --resume` verifies ownership, restores one T4, retries GPU capacity, reuses the SHA-verified uploaded payload and resumes the original workflow. Current machine is n1-standard-2; the actual zone and cleanup are recorded in cloud_status.json.

T4 capacity queue: after all initial attempts and 12 restarts failed, `queue_t4.py` retries this prepared VM every five minutes for at most six hours. It never switches GPU type. The queue stops on setup/encoding/verification errors instead of looping silently, and continues Devign -> local verified import -> ReVeal -> local verified import -> cleanup if T4 becomes available. Keep the local machine running for orchestration and result retrieval. Status: runtime/queue_status.json and cloud_status.json. No embeddings have been produced as of queue initialization.

Time-bound provisioning was enabled using the official Compute Engine policy: Standard T4, maxRunDuration 10800 seconds, NO_RESERVATION and instanceTerminationAction DELETE. Boot disk autoDelete was explicitly set FALSE first, so an expired VM retains the prepared payload/results for recovery. The final successful cleanup explicitly deletes the boot disk; until then, a stopped retained 100 GB disk still incurs storage charges. This policy also failed to acquire immediate T4 capacity. L4 fallback has only been proposed to the user and has not been created. Cloud Billing Catalog pricing lookup returned SERVICE_DISABLED; no Billing API or API key was enabled/created.

## L4 fallback authorized 2026-10-14

One g2-standard-4 (1 L4, 4 vCPU, 16 GiB) in europe-west4 is authorized at up to USD 1/hour, max 10800 seconds of VM runtime. Catalog upper bound: USD 0.742916046/hour, excluding disk, network and public IPv4. Exact SKU evidence: runtime/l4_price_verified.json.

The original T4 VM was deleted with its boot disk preserved. L4 reuses that disk, including the uploaded payload, pinned model and installed environment. queue_l4.py follows the submitted Flex-start operation for up to two hours, then invokes cloud_job.py --resume. Do not launch a second controller while it is running. Runtime state is in runtime/cloud_status.json; logs are runtime/l4_queue.log and runtime/l4_queue_error.log. The Windows machine must remain awake and online for polling, downloads and local import. GPU runtime is capped in the cloud even if the local controller disconnects.

Worker GPU assertion now permits T4/L4; its updated SHA is recorded in runtime/payload/input_manifest.json. The controller deploys both small files after validating/extracting the unchanged original archive. Dataset/cohort identities, model weights and encoder implementation remain pinned. Completed vector caches can be reused; old exit markers are cleared for L4 so the worker rebuilds its archive with current provenance. Results are imported only after ordered ID/code-hash, file SHA, shape, float32 and finite-value checks.
