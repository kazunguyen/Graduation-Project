# CONTRACT — shared inference inputs

Đây là thư mục chứa các artifact dùng chung cho mọi inference trong
`Grace-with-filters-v2`. Contract chính vẫn là
`../STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`.

## Đã chốt

- `datasets/hf/`: snapshot Parquet tải từ Hugging Face theo revision bất biến.
- `datasets/dataset_manifest.json`: số dòng, schema label và SHA-256 của từng file.
- `prompt/prompt_template.txt`: prompt chung; mọi renderer phải giữ nguyên format và giới hạn context trong evaluation contract.
- `parser/parse_prediction.py`: parser chung. Parser không được tự động đổi response lỗi thành nhãn 0/1.
- `schemas/`: schema dữ liệu canonical và schema response của LLM.

## Quy tắc prompt/parser

Prompt yêu cầu model trả về đúng một ký tự ở dòng cuối không rỗng: `1` nếu
vulnerable, `0` nếu non-vulnerable. Phần giải thích ở các dòng trước được giữ
lại làm raw response nhưng chỉ dòng cuối được dùng để parse. Response thiếu,
có cả hai nhãn, hoặc dòng cuối không đúng định dạng là `invalid`.

Không dùng trực tiếp các file `@main` từ mạng trong run. Run phải đọc snapshot
local, kiểm tra `dataset_manifest.json`, và ghi hash của contract, prompt đã
render cùng raw response vào trace.
