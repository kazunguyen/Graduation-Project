# ReVeal CPG artifacts

Đặt canonical CPG JSONL và manifest tái trích xuất của ReVeal tại đây. Mỗi row phải có `record_id`, `code_sha256`, `graph_status`, `nodes`, `edges`; không ghép theo thứ tự dòng.

## Tình trạng đầu vào có sẵn

Nguồn gần nhất là `GRACE_V5_V1_GEPA_Contracted/[src]/02_graph_evidence/output/v5_reveal_test_full/graphs.jsonl` (2,274 rows; SHA-256 `5b31ee65953d6d23401c0effab6ef8263d135d843128a5c1a78084fca967faf3`). IDs/hash khớp frozen targets, nhưng toàn bộ 2,274 row có `nodes=[]`; 2,045 row có edges và status `joern_exported`, 229 row rỗng. Do đó artifact này chỉ là nguồn chẩn đoán/tái sử dụng một phần, chưa phải CPG parse hoàn chỉnh.

Không có CPG nào được đặt trong thư mục này cho tới khi schema, node/edge coverage và code-hash alignment được xác nhận. Chạy validator từ `Contract/README.md` sau khi chuẩn hóa artifact.
# Reveal CPG / PDG artifacts

The frozen test targets are fixed by `../Contract/reveal_test_manifest.json`.
The V5 run already contains Joern `target.bin` and PDG DOT artifacts under
`GRACE_V5_V1_GEPA_Contracted/[src]/02_graph_evidence/output/v5_reveal_test_full/cpg/`.
Its `graphs.jsonl` is **not** graph-claim-ready: all 2,274 serialized rows have
empty parsed node lists (although many have exported edges). Do not consume
that JSONL as the final CPG.

Run `../trich-xuat-lai-cpg-and-graphverb.ipynb` to reparse those existing DOTs,
verify each join by `record_id` + `code_sha256`, and re-run Joern only for
records that still lack either nodes or edges. Outputs go to
`reveal_test_full/graphs.jsonl`, `reused_cpg_index.jsonl`, and `manifest.json`.
The raw CPGs are referenced by path rather than copied, to avoid duplicating
large binary artifacts. The notebook reports graph readiness explicitly.
