# Plan làm lại V1/V2 trên Devign và ReVeal

## Mục tiêu và nguyên tắc quyết định

Mục tiêu không phải tạo bốn bảng điểm độc lập rồi chọn ô có F1 cao nhất. Cần
trả lời được một câu hỏi có thể kiểm chứng:

> Trên **cùng một tập target và cùng điều kiện chạy**, V2 có cải thiện đáng tin
> hơn V1 hay không, và kết luận đó có lặp lại được trên Devign lẫn ReVeal không?

Trong plan này, `V1` là baseline GRACE đã được chốt lại để tái lập; `V2` là
phiên bản GRACE có thành phần cải tiến cần kiểm tra. Nếu tên implementation
thực tế khác, phải ghi mapping chính xác vào run ledger; không được thay đổi
định nghĩa V1/V2 giữa các lần chạy.

Devign và ReVeal được đánh giá **riêng**. Không cộng chung accuracy/F1 của hai
dataset vì tỷ lệ nhãn và độ khó khác nhau, đặc biệt ReVeal lệch mạnh về lớp
safe. Devign validation/test cũng không được dùng để chọn cấu hình cho ReVeal,
và ngược lại.

## Ma trận cần trả lời

| Dataset | V1 | V2 | So sánh hợp lệ |
| --- | --- | --- | --- |
| Devign | Baseline đã đóng băng | Cải tiến, chỉ đổi đúng giả thuyết của V2 | Ghép từng `record_id` giống nhau |
| ReVeal | Baseline đã đóng băng | Cải tiến, cùng giả thuyết V2 | Ghép từng `record_id` giống nhau |

Mỗi hàng được chạy với cùng backbone, revision model, temperature/seed, giới
hạn token, parser, split, danh sách target, candidate pool và prompt budget.
Nếu V2 bắt buộc có thêm context (ví dụ graph), phải tạo ablation `V2 - thành
phần mới` với mọi thứ còn lại giữ nguyên; không dùng V1 đã thay đổi nhiều thứ
để kết luận riêng cho graph hoặc retriever.

## Cổng 0 — Chốt định nghĩa trước khi chạy

**Đầu ra:** `experiment_registry.yaml` và bốn run card trống:
`devign_v1`, `devign_v2`, `reveal_v1`, `reveal_v2`.

1. Viết một bảng V1/V2 gồm: embedding/retrieval, rule chọn demo, số demo,
   graph và graph verbalization, prompt, thứ tự demo, truncation, parser,
   fallback, checkpoint và model. Mỗi dòng đánh dấu `giống nhau`, `V2 khác có
   chủ ý`, hoặc `khác ngoài ý muốn`.
2. Chỉ định **một giả thuyết V2** cho vòng đầu. Khuyến nghị: "bằng chứng
   graph/guard-sink thực sự đi vào prompt giúp phân biệt tốt hơn source code
   đơn thuần". Không gộp MMR, đổi số demo, đổi prompt, đổi model và graph vào
   một V2 rồi gọi chung là cải tiến.
3. Khóa contract hiện hành: snapshot dataset, canonical schema, strict parser
   và prompt template. Ghi hash Git, hash contract và hash dataset manifest.
4. Quy ước split: train chỉ làm retrieval pool; validation chỉ chọn cấu hình
   và làm audit; test bị khóa cho đến khi chọn xong một cấu hình duy nhất.
5. Quy ước dừng: không chạy test/không mở rộng số target nếu raw response,
   target ID, prompt, graph/retrieval artifact hoặc parser report còn thiếu.

**Gate qua vòng:** `verify_contract.py` và `audit_contract.py` pass; mọi run
card có đầy đủ trường bắt buộc; không còn chỗ nào target label đi vào
retrieval/prompt.

## Cổng 1 — Đối soát V1/V2 cũ, chưa gọi model mới

**Mục đích:** tách phần lịch sử có thể tin cậy khỏi phần chỉ được phép gọi là
archival result.

| Việc | V1 | V2 | Devign | ReVeal |
| --- | --- | --- | --- | --- |
| Inventory prompt/raw response/prediction theo ID | bắt buộc | bắt buộc | bắt buộc | bắt buộc |
| Re-parse bằng parser của thời điểm đó và strict parser mới | nếu còn raw response | nếu còn raw response | bắt buộc | bắt buộc |
| Audit graph đã thật sự vào prompt | nếu có graph claim | bắt buộc nếu V2 claim graph | bắt buộc | bắt buộc |
| Audit retrieval/demo/fallback | bắt buộc | bắt buộc | bắt buộc | bắt buộc |
| Đánh dấu khả năng paired comparison | chỉ khi ID trùng | chỉ khi ID trùng | riêng | riêng |

Các CSV cũ thiếu ID hoặc raw response không bị xóa, nhưng chỉ ghi là
`historical / archival`. Chúng không được dùng để kết luận V2 hơn V1, tính
McNemar hoặc bootstrap ghép cặp. Kết quả audit hiện có đã cho thấy Devign
staged có graph rỗng; artifact này không được đưa vào bất kỳ lập luận
"graph giúp ích" nào.

**Gate qua vòng:** có bảng audit cho mỗi dataset/version, biết chính xác những
artifact nào truy vết được, và không còn kết luận dựa trên run cũ không có ID.

## Cổng 2 — Lập bộ dev chung cho từng dataset

**Đầu ra cho Devign và ReVeal, tách thư mục:** target manifest public không
nhãn, sealed label sidecar, target-ID list, seed và class count.

1. Lấy toàn bộ validation trước. Nếu chi phí chưa cho phép, lấy một subset
   stratified cố định theo nhãn và `record_id`; subset đó phải dùng cho cả V1
   và V2. Chỉ giảm target gọi LLM, không giảm retrieval pool train.
2. Giữ Big-Vul train làm kho patch/evidence nếu thử Delta-GRACE; tuyệt đối
   không lấy Devign/ReVeal validation/test vào kho demo/evidence.
3. Kiểm duplicate exact-code, near-duplicate, project/commit (nếu metadata
   cho phép) giữa target và retrieval pool. Ghi những ca không kiểm được, thay
   vì giả định không rò rỉ.
4. Tạo prediction file trống theo target ID cho V1 và V2 để buộc hai run trả
   về đúng cùng một tập. Invalid response vẫn được giữ là invalid, không tự
   gán thành `0`.

Lưu ý về mẫu: Devign validation có phân bố tương đối cân bằng hơn, còn ReVeal
validation/test lệch lớp safe. Với ReVeal, phải báo positive rate, MCC,
balanced accuracy, precision/recall/F1 và hai baseline trivial; accuracy đơn
thuần không có giá trị để chọn V2.

**Gate qua vòng:** V1/V2 trong từng dataset có cùng danh sách target ID và
manifest xác nhận nhãn không xuất hiện trong retrieval/prompt input.

## Cổng 3 — Xác thực cơ chế trước benchmark

Đây là phần bắt buộc trước khi mua một benchmark lớn. Mỗi dataset lấy 50
target, có cả hai nhãn nếu có thể; cùng target được dùng để so sánh V1/V2.

### Nếu V2 thay retrieval / selector

1. Cố định candidate pool top-50 ban đầu cho V1, V2 và random-demo control.
2. Log toàn bộ candidate, score từng feature, demo cuối cùng, fallback và lý
   do fallback.
3. Chấm mù độc lập các cặp target-demo: sink, biến đi vào sink, guard, thứ tự
   guard/sink, đường đi không được bảo vệ, dòng code bằng chứng hoặc `chưa xác
   định`. Dùng template `manual_retrieval_review_template.csv`.
4. So với random cards từ cùng pool. Không dùng label agreement hoặc cùng CWE
   làm bằng chứng rằng retrieval hiểu cơ chế bảo mật.

### Nếu V2 thêm graph / graph verbalization

1. Chỉ dùng card có `graph_status=joern_exported`; log coverage, lỗi export,
   node/edge và phần bị truncation cho **từng dataset/run**.
2. Đối chứng `code-only` với `code + graph`: cùng target, demos, thứ tự,
   instruction và token budget; chỉ bỏ phần graph khỏi prompt.
3. Duyệt tay một mẫu graph và code gốc để xác nhận guard có bảo vệ đúng biến
   đi vào sink. Graph rỗng/không export không được im lặng thay bằng text
   placeholder.

### Controls chung cho V2 cũ kiểu contrastive

- Đảo thứ tự vulnerable/safe demo.
- Label-flip: giữ nguyên code, demo và order, chỉ đảo nhãn hiển thị; chạy một
  lặp lại không flip để đo dao động LLM.
- Nếu top-50 không có demo cần thiết, thống kê fallback thay vì chèn 5 mẫu train
  đầu tiên không liên quan.

**Gate qua vòng:** manual review và control không cho thấy V2 chỉ hưởng lợi từ
leakage, prompt-label bias, fallback hoặc graph giả. Nếu không qua gate, sửa
cơ chế rồi quay lại Cổng 3; chưa benchmark.

## Cổng 4 — Thí nghiệm dev có kiểm soát

Chạy theo thứ tự sau cho **Devign validation trước**, sau đó lặp lại chính xác
protocol trên **ReVeal validation**. Không tinh chỉnh V2 dựa trên ReVeal sau
khi đã xem kết quả test của nó.

| Thứ tự | Run | Câu hỏi trả lời | Thứ được phép thay đổi |
| --- | --- | --- | --- |
| 1 | V1 source-only | Baseline thật sự làm được gì? | Không có thành phần V2 |
| 2 | V2 ablation-off | Infrastructure/prompt của V2 có tự gây khác biệt không? | V2 nhưng tắt thành phần giả thuyết |
| 3 | V2 ablation-on | Thành phần V2 có tạo chênh lệch không? | Bật đúng một thành phần |
| 4 | control | Kết quả có do thứ tự/nhãn demo/random demo không? | Một control đã đăng ký |

Mỗi run lưu raw response, parsed prediction, invalid reason, prompt hash,
demo/card ID, graph coverage, chi phí và run ledger. Chấm bằng evaluator chung
trên cùng ID; báo confusion matrix, coverage/invalid rate, predicted-positive
rate, precision, recall, F1, MCC, balanced accuracy, always-vulnerable và
always-safe baseline. V1–V2 chỉ được so bằng chênh lệch ghép cặp kèm bootstrap
CI 95% (và McNemar nếu điều kiện dữ liệu đáp ứng).

**Quy tắc chọn cấu hình:** chọn trước metric chính là MCC và balanced accuracy,
không phải F1. V2 chỉ được qua dev nếu chênh lệch theo hai metric này có hướng
tốt, CI ghép cặp không mâu thuẫn mạnh với cải thiện, coverage không giảm bất
thường, và control không bác bỏ cơ chế.

## Cổng 5 — Khóa cấu hình, chạy test và kiểm tra external

1. Sau dev, chọn **một** cấu hình V1 và **một** cấu hình V2. Freeze commit,
prompt, card index, target list, seed/model revision và ngân sách.
2. Chạy hai cấu hình trên Devign test cùng target ID; đánh giá ghép cặp.
3. Chạy lại hai cấu hình không chỉnh sửa trên ReVeal test; đánh giá ghép cặp.
4. Báo cáo kết quả theo dataset trước, sau đó mới viết kết luận tổng quát:
   - V2 thắng nhất quán ở cả hai;
   - V2 chỉ hữu ích ở Devign hoặc ReVeal;
   - V2 không đáng tin / giả thuyết bị bác bỏ.
5. Phân tích lỗi theo prediction bias, invalid output, graph coverage, loại
   sink/guard và những ca V1/V2 bất đồng. Không chọn ví dụ minh họa sau khi đã
   biết kết quả mà không nêu quy tắc lấy mẫu.

## Phân công thực tế

| Việc | Dũng | Hiếu | Cùng chịu trách nhiệm |
| --- | --- | --- | --- |
| Freeze V1/V2, graph và prompt thực | chủ trì | review | run cards và ledger |
| Parser/checkpoint/mock/fallback | review | chủ trì | regression tests |
| Artifact audit cũ | chủ trì | hỗ trợ | phân loại archival/usable |
| Retrieval + security signature | hỗ trợ | chủ trì | manual blind review |
| Evaluator/split/metric/baseline | cùng | cùng | không đổi evaluator theo run |
| Dev/test execution và viết kết luận | cùng | cùng | không mở test sớm |

## Tiêu chí kết thúc và nhánh dừng

Kết luận "V2 tốt hơn V1" chỉ hợp lệ nếu có artifact đầy đủ, cùng ID, không
leakage, manual review/control đạt, improvement MCC/balanced accuracy được xác
nhận ghép cặp trên test và không phụ thuộc vào một dataset duy nhất mà vẫn được
diễn giải như phổ quát.

Nếu MCC vẫn gần 0 sau Cổng 3–4 hoặc control cho thấy prediction đổi theo label
demo/thứ tự hơn theo code, dừng thêm component. Báo cáo kết quả âm với failure
mode cụ thể (parser/coverage graph/retrieval shift/prompt bias/label noise) là
kết quả hợp lệ và đáng tin hơn một F1 cao không giải thích được.

## Thứ tự công việc ngắn gọn

1. Cổng 0–1: chốt V1/V2 và audit toàn bộ artifact cũ.
2. Cổng 2: tạo dev manifest chung cho Devign và ReVeal.
3. Cổng 3: xác minh retrieval/graph + controls trên mẫu nhỏ.
4. Cổng 4: bốn run dev có đối chứng, chọn đúng một cấu hình.
5. Cổng 5: freeze rồi chạy test Devign và ReVeal, phân tích lỗi và viết báo cáo.
