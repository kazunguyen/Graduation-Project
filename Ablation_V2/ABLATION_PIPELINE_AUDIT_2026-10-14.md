# Ablation pipeline audit — 2026-10-14

## Finding

The fast Ablation_V2 runs do not execute the Reproduced-Code-Based method. This is an implementation mismatch, not evidence that a full CodeT5 preparation finished unusually quickly.

## Evidence

- Reproduced-Code-Based runs through reproduction_pipeline.py. Pipeline.prepare() calls encode() and semantic_candidates(); encode() uses a real T5Encoder/CodeT5 model, then the code profile fits whitening and does native semantic top-5 plus lexical/syntactic reranking.
- The Devign/Reveal Full-cai-tien pipelines used by the existing Ablations import no CodeT5 encoder. Their retrieval uses regex-derived token/call/guard Jaccard. The old leave-one-out ablation_runner.py delegates to those Full-cai-tien pipelines.
- The single-addition runners import Full-cai-tien/full_cai_tien_pipeline.py; they do not import Reproduced-Code-Based/reproduction_pipeline.py. Per user direction on 2026-10-14, their fail-closed RuntimeError was removed so notebooks can run; this does not change their pipeline lineage.
- The only CodeT5 vector manifests currently present are tiny CPU smoke caches with shapes 2x768 and 1x768. There are no full train/target CodeT5 caches in shared_cache/codet5.
- gpu_embedding_job/runtime/cloud_status.json reports queued_waiting_for_l4, phase waiting_for_l4_capacity, and both Devign and Reveal jobs pending. The full GPU embeddings have not been imported.

## Scope

Existing Full-cai-tien and No-C results remain historical results of that separate pipeline. They cannot answer whether improvements built on Reproduced-Code-Based help. Do not overwrite or relabel those artifacts; preserve their provenance.

Before running corrected Code-Based arms, port the controls into Reproduced-Code-Based/reproduction_pipeline.py so every arm keeps the same CodeT5 encoder outputs, common top-50 candidates, model, cohort, graph representation, prompt budget, parser and evaluator. Then compare the Code-Based baseline against baseline-plus-Ci. Cache reuse may make encoding much faster after the full, hash-verified CodeT5 caches have been created; the first full encoding still depends on the queued GPU job.
