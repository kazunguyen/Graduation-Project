# GRACE Enhanced — Graduation Project

Pipeline cải tiến dựa trên bài báo **GRACE: Empowering LLM-based Software Vulnerability Detection**.

## Notebooks

| File | Mô tả | Chạy sau |
|------|--------|----------|
| `setup_and_run_wsl.ipynb` | **Pipeline chính** (C1+C2+C4): Tri-signal Retrieval + Stratified Demo + MCC | — |
| `optimize_prompt_dspy.ipynb` | **C3 — DSPy+GEPA**: Tối ưu prompt tự động bằng Genetic-Pareto | Sau khi có `devign_test_processed.json` |

## Luồng chạy

```
[Bước 1] setup_and_run_wsl.ipynb
    ├── Tải dataset Devign (function.json)
    ├── Chia Train/Val/Test = 8:1:1
    ├── Trích CPG (Joern) cho TEST
    ├── Sinh SimSBT (tree-sitter) cho TRAIN
    ├── Encode BGE-Code-v1 → Qdrant + BM25 index
    ├── Stratified Retrieval → devign_test_processed.json
    └── Chạy basep.py + llmpre.py → metrics (Acc, P, R, F1, MCC)

[Bước 2 — tuỳ chọn] optimize_prompt_dspy.ipynb
    ├── Load val set + demonstrations
    ├── Định nghĩa DSPy Signature + GRACEEnhancedDetector
    ├── CWE-aware metric cho GEPA
    ├── Chạy GEPA → optimized_prompt.json
    ├── Evaluate trên test set với optimized prompt
    └── Bảng so sánh: Baseline vs GRACE vs GRACE+GEPA
```

## 4 Đóng góp chính

| # | Tên | Công cụ | Notebook |
|---|-----|---------|----------|
| C1 | Tri-signal Hybrid Retrieval | BGE-Code-v1 + BM25 + Qdrant + Weighted RRF | setup_and_run_wsl |
| C2 | Stratified Demonstration Retrieval | Pool vuln/non-vuln độc lập | setup_and_run_wsl |
| C3 | DSPy + GEPA Prompt Optimization | DSPy ≥ 2.6, CWE-aware metric | optimize_prompt_dspy |
| C4 | MCC Metric | scikit-learn `matthews_corrcoef` | cả 2 notebooks |

## Yêu cầu môi trường

- WSL (Ubuntu)
- Python 3.12 với venv tại `/mnt/c/MY-FILES/LAB-THAY-THO/.venv`
- Vertex AI (Qwen3-Coder-480B) — cần `gcloud auth application-default login`
- Joern: Lấy từ `../Grace-Code-Based/Joern/` (symlink tự động)