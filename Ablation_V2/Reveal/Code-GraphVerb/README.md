# ReVeal GraphVerb artifacts

Đặt GraphVerb JSONL và manifest tại đây sau khi tạo từ CPG đã validate. Schema tối thiểu: `record_id`, `code_sha256`, `graph_status`, `graph_view`, `graphverb`.

Hiện chưa có GraphVerb được chứng minh khớp canonical ReVeal test cohort 2,274 mẫu. Một số GraphVerb ở pipeline external Reveal/V2 có thể thuộc cohort khác; chỉ được tái sử dụng sau khi mọi ID và `code_sha256` khớp `Contract/reveal_test_manifest.json` và targets nguồn.
# Reveal GraphVerb artifacts

The old `GRACE-with-filters/step_14_external_reveal_test` GraphVerb output is
from an external-test build (2,238 rows), not the frozen 2,274-row ablation
manifest. It is not adopted as the canonical artifact. The extraction notebook
regenerates GraphVerb from the hash-aligned V5 Joern DOT/CPG artifacts and
writes `reveal_test_full/graphverb.jsonl` plus its manifest here.

Only rows with `graph_status: joern_exported` and non-empty node/edge slices
count as real graph evidence. Failed/empty records keep an explicit fallback;
they must not be reported as real GraphVerb coverage.
