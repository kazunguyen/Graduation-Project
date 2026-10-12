# Runbook cho GRACE V3 và V4

## Phân biệt hai phiên bản

- `GRACE_V3_EnhancedV1_Contracted`: tái lập Enhanced V1 xác nhận được: C1,
  C2 và C4. GEPA/C3 là ablation riêng, không phải default.
- `GRACE_V4_EnhancedV2_Contracted`: tái lập V2 trên nền V3: C5 graph
  verbalization, C6 slicing, C7 security-CoT và C8 MMR. Không bật cả bốn rồi
  tuyên bố tác dụng của một thành phần.

Cả hai đọc trực tiếp `STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`.
Không truyền model, seed, parser, token limit, dataset revision hay retrieval
pool bằng một config copy khác. Mỗi lượt chạy còn phải chọn đúng một file
`[CONTRACT]/runs/*.yaml`; executor ghi SHA-256 của file này, contract chung,
version spec và artifact vào `00_contract_audit/output/<run_id>/run_ledger.json`.
Notebook không có biến thí nghiệm tự do. `JOERN_HOME`, `VERTEX_PROJECT`,
`VERTEX_LOCATION` là thông tin môi trường máy chạy, không ảnh hưởng protocol và
được ledger ghi lại.

## Lần chạy đầu tiên: kiểm tra contract

Chạy từ `Graduation-Project`:

```powershell
python .\Grace-with-filters-v2\[CONTRACT]\verify_contract.py

python .\GRACE_V3_EnhancedV1_Contracted\[src]\00_contract_audit\code\audit_runtime_contract.py `
  --dataset devign --split validation
python .\GRACE_V4_EnhancedV2_Contracted\[src]\00_contract_audit\code\audit_runtime_contract.py `
  --dataset devign --split validation

python .\GRACE_V3_EnhancedV1_Contracted\[src]\00_contract_audit\code\audit_runtime_contract.py `
  --dataset reveal --split validation
python .\GRACE_V4_EnhancedV2_Contracted\[src]\00_contract_audit\code\audit_runtime_contract.py `
  --dataset reveal --split validation
```

Mỗi lệnh ghi provenance gồm hash contract/spec và các giá trị runtime đã resolve.
Nếu model, seed `42`, strict parser hoặc snapshot path không xuất hiện đúng từ
YAML chung thì dừng; không vá bằng cách hardcode ở script.

## Chạy một cohort đã đóng băng

Từ từng thư mục V3 hoặc V4, notebook mặc định chọn `devign_test_full.yaml` và
chạy toàn bộ test Devign. Chạy ReVeal bằng `reveal_test_full.yaml` trong một lượt
riêng; không gộp metric hai dataset. Hai file `*_validation_smoke25.yaml` chỉ là
smoke test kỹ thuật, không phải kết quả xác nhận.

```powershell
$env:JOERN_HOME = '/opt/joern'
python "[src]/_shared/run_frozen.py" --run-config "[CONTRACT]/runs/devign_test_full.yaml" --stage all
```

V3/V4 runner tự nạp `VERTEX_PROJECT` và `VERTEX_LOCATION` từ
`Graduation-Project/.env`; biến môi trường đã export trực tiếp được ưu tiên.
Không đưa credential/service-account secret vào ledger hoặc YAML thí nghiệm.

Có thể chạy riêng `audit`, `targets`, `graphs`, `retrieve`, `prompts`, `infer`
hoặc `evaluate`; nhưng mọi stage đều resolve lại cùng YAML, và không nhận các cờ
đổi dataset/split/limit/selector/graph view. `target_limit: null` trong YAML test
nghĩa là toàn bộ split test. Joern chạy bằng CPU/RAM trên Linux/WSL, retrieval là
CPU và inference diễn ra từ xa trên Vertex.

## Lộ trình chạy khi port các stage V3/V4

1. Tạo manifest mới từ **snapshot contract** cho `devign/validation` và
   `reveal/validation`. Public target không có label; sealed sidecar chỉ được
   evaluator mở.
2. Lập retrieval pool từ full train cùng dataset. Rank C1/C2/C8 không đọc
   target label. Nếu display label của demonstration thì label đó là của train
   demo, sau khi rank xong.
3. Export Joern lại cho target IDs mới, lưu code hash, lệnh, stdout/stderr,
   node/edge count và `graph_status`. V3 dùng raw graph; V4 mới tạo graph
   verbalization/slice từ đúng artifact này.
4. Đóng băng prompt, demo IDs và prompt hash. V3 dùng raw graph/ICL; V4 chạy
   ablation raw graph → GraphVerb → slice → CoT → MMR, mỗi lượt chỉ thay một
   biến. Output parser phải kết thúc bằng chính xác `0` hoặc `1`.
5. Chạy Vertex với model/temperature/seed/max tokens/retry policy từ YAML. Giữ
   raw response, kể cả request exhausted/invalid.
6. Đánh giá bằng parser chung, trên cùng target IDs trong từng dataset. Báo MCC,
   balanced accuracy, F1, positive rate, coverage/invalid và two trivial
   baselines. Chỉ sau khi chốt config validation mới chạy test một lần.

## Được tái sử dụng từ V1/V2 cũ

| Artifact cũ | Được dùng thế nào | Điều kiện |
| --- | --- | --- |
| `Joern/` hoặc Joern Linux bundle | Dùng toolchain export lại | Ghi version + command; export lại trên source hash mới |
| CodeT5/BGE tokenizer, model weights, local model cache | Dùng để encode lại train/target contract | Không dùng embedding/index `.npz/.pkl` cũ trực tiếp |
| Logic C1 tri-signal, C2 stratified retrieval | Port thành function mới có trace score/fallback | Candidate pool full train, rank không đọc target label |
| Logic C5–C8 ở `GRACE_V2_CoT_GraphVerb` | Port thành từng ablation riêng | Rendered prompt phải dùng strict `0/1`; không dùng parser keyword cũ |
| Notebook/command Joern | Tham khảo để dựng stage export | Không dùng graph placeholder; log export failure |
| Raw response cũ có ID + prompt + code hash | Chỉ dùng audit/reparse/đối chiếu | Không đưa vào training, selection hay paired test mới |

## Không được tái dùng trực tiếp

- `GRACE_V2_CoT_GraphVerb/*/processed/test_v2_processed.json`, các
  `checkpoints/*.pkl`/`.npz`, `results/*.csv` và legacy CSV V1/V2: chúng thiếu
  đầy đủ ID/raw response/prompt hoặc được sinh theo split/config cũ.
- CPG/graph cache cũ nếu không có map một-một từ `record_id` mới sang code hash
  và Joern version/command.
- Model/provider, temperature, seed, token limit, parser hoặc labels copy từ
  script V1/V2 cũ. Những giá trị này bắt buộc lấy từ YAML chung.
- Kết quả validation/test cũ để tune GEPA, threshold, selector hoặc chọn prompt.

## Quy tắc tái sử dụng an toàn

Một cache chỉ được nhận lại khi manifest mới ghi được: origin path, source
code hash, dataset revision/split, tool/model revision, config hash và mapping
`record_id` một-một. Thiếu một trong các trường này: rebuild cache, nhưng vẫn
giữ artifact cũ trong audit để so sánh lịch sử.
