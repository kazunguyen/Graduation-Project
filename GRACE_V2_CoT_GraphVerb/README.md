# GRACE V2 — CoT + Graph Verbalization

Pipeline cải tiến thế hệ 2 dựa trên **GRACE Enhanced** (C1–C4), bổ sung 5 đóng góp mới (C5–C9).

## Cấu trúc output

Mỗi dataset có **folder riêng** với cấu trúc con thống nhất:

```
GRACE_V2_CoT_GraphVerb/
├── devign/                         ← Output cho Devign
│   ├── checkpoints/                ← Checkpoint sau mỗi bước pipeline
│   │   ├── step2_data.pkl          ← Train/test data lists
│   │   ├── step3_cpg.pkl           ← CPG verbalized + raw
│   │   ├── step4_sbt.pkl           ← SimSBT train + test
│   │   ├── step5_bge.npz           ← BGE embeddings
│   │   ├── step6_indexes.pkl       ← Index build status
│   │   └── step7_retrieval.pkl     ← Demonstrations (mỗi 50 samples)
│   ├── cache/                      ← Cache nặng (dùng lại)
│   │   ├── bm25_cache.pkl
│   │   └── qdrant_db/
│   ├── results/                    ← Kết quả cuối cùng
│   │   ├── v2_baseline.csv         ← Predictions (mỗi sample = 1 checkpoint)
│   │   ├── v2_grace.csv
│   │   └── comparison.json
│   ├── logs/                       ← Log files
│   │   ├── v2_baseline.log
│   │   └── v2_grace.log
│   ├── processed/                  ← Dữ liệu đã xử lý
│   │   └── test_v2_processed.json
│   └── scripts/                    ← Scripts (auto-generated)
│       ├── v2_baseline.py
│       └── v2_grace.py
│
├── reveal/                         ← Output cho Reveal (cùng cấu trúc)
│   └── ...
│
├── setup_and_run_wsl.ipynb         ← Pipeline notebook chính
├── analysis.md                     ← Phân tích điểm yếu v1
└── README.md
```

## Checkpointing

**Mỗi bước pipeline đều có checkpoint riêng:**

| Bước | Checkpoint | Nội dung |
|------|-----------|----------|
| 2. Data loading | `step2_data.pkl` | Train/test code + target lists |
| 3. CPG extraction | `step3_cpg.pkl` | Verbalized graph + raw nodes/edges |
| 4. SimSBT | `step4_sbt.pkl` | Train + test SBT sequences |
| 5. BGE encoding | `step5_bge.npz` | Train + test embedding vectors |
| 6. Indexes | `step6_indexes.pkl` | Build status flag |
| 7. Retrieval | `step7_retrieval.pkl` | Demonstrations (checkpoint mỗi 50 samples) |
| 11-12. Inference | `v2_baseline.csv` / `v2_grace.csv` | CSV được ghi sau **mỗi sample** |

**Resume tự động**: Nếu pipeline bị gián đoạn, chạy lại cell sẽ tự động load checkpoint và tiếp tục từ chỗ dừng.

## Chuyển dataset

Chỉ cần thay đổi **1 biến** ở Bước 0:

```python
DATASET = 'devign'  # → đổi thành 'reveal' là xong
```

Tất cả folders, cache, checkpoints, outputs sẽ tự động nằm trong `./reveal/` thay vì `./devign/`.

## 5 Cải tiến

| # | Tên | Mô tả | Tham khảo |
|---|------|--------|-----------|
| C5 | Graph Verbalization | Chuyển CPG thành NL description | "Talk like a Graph" (ICLR 2024) |
| C6 | Graph Slicing | Backward slice từ sink APIs | "SVulD" (2023) |
| C7 | Chain-of-Thought Prompt | Suy luận 5 bước có cấu trúc | "LLM4Vuln" (2024) |
| C8 | MMR Demo Selection | Relevance + diversity (λ=0.6) | "What Makes Good ICL Examples" (2022) |
| C9 | Self-Consistency | Majority voting ×3 (optional) | "Self-Consistency" (ICLR 2023) |

## Yêu cầu

- WSL (Ubuntu)
- Python 3.12 với venv
- Vertex AI — `gcloud auth application-default login`
- Joern: symlink tự động từ `../Joern/` hoặc `../../Grace-Code-Based/Joern/`
