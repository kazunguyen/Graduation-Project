# Manifest của lượt chạy

**Tiếng Việt** | [English](README.en.md)

[README gốc](../README.md) · [Phần VII trong README gốc](../README.md#vii-manifest-của-lượt-chạy)

[build_manifest.py](build_manifest.py) ghi danh sách tệp (SHA-256, kích thước) mà các bảng ở Phần V, VI, VIII của README gốc dựa vào, kèm commit git (và thay đổi chưa commit), phiên bản Python và thư viện. Chạy trong WSL từ thư mục gốc repo, với môi trường của [LAVE](../LAVE/README.md) đã kích hoạt.

```bash
python manifest/build_manifest.py            # ghi manifest/manifest.json
python manifest/build_manifest.py --verify   # băm lại và báo tệp thiếu hoặc đổi
```

- **Output:** [manifest.json](manifest.json), gồm các khóa:

| Khóa | Nội dung |
|---|---|
| `git` | Commit, nhánh, tag tại commit và các thay đổi chưa commit |
| `environment` | Phiên bản Python, nền tảng và thư viện |
| `tracked_files` | Mọi tệp git theo dõi (mã và output đã commit) |
| `inputs` | Bảng nhãn frozen, manifest của freeze và cache embedding, điểm benchmark và registry ngưỡng |
| `benchmark` | `GRACE/benchmarking/output` và `GRACE/history` |
| `lave` | `LAVE/input` và `LAVE/output` |
| `pqve` | `PQVE/output` |
| `evaluation` | `evaluating/results`, `LAVE_Ablations/{output,results}`, `Complementarity/{output,results}` |
