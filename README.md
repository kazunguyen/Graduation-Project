# GRACE project: phiên bản, kết quả và cách chạy

README này là bản đồ các nhánh cải tiến hiện có. “Contract run” nghĩa là lần chạy lấy dataset/split, model, parser, prompt budget, retry và cách tính metric từ [`STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`](<./STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml>) và run config đã đóng băng. Kết quả lịch sử không tự động trở thành contract result chỉ vì được chạy lại bằng cùng model.

## Tóm tắt các nhánh

| Nhánh | Nền tảng và thay đổi | Trạng thái / kết luận về phạm vi |
|---|---|---|
| [`Reveal_grace_enhanced`](<./Reveal_grace_enhanced/>) — Enhanced V1 lịch sử | C1 tri-signal retrieval (BGE-Code-v1, BM25, SimSBT/weighted fusion), C2 stratified demos, C3 DSPy/GEPA, C4 MCC. | Bản nghiên cứu lịch sử, chưa đánh giá theo contract chung. Có notebook pipeline và notebook GEPA riêng. |
| [`GRACE_V2_CoT_GraphVerb`](<./GRACE_V2_CoT_GraphVerb/>) — Enhanced V2 lịch sử | Theo báo cáo, phát triển từ hướng V1 và thêm graph verbalization, graph slicing, security CoT, MMR; self-consistency là tùy chọn. Kết quả V2 được báo cáo là cấu hình **không GEPA**. | Notebook lịch sử; split/parser/model và trace không được xác nhận theo contract chung. Không dùng kết quả cũ để kết luận hơn/kém V3/V4/V5. |
| [`GRACE_V3_EnhancedV1_Contracted`](<./GRACE_V3_EnhancedV1_Contracted/>) — V1 contract, không GEPA | Bản contract của cấu hình V1 ổn định C1/C2/C4 theo README: raw Joern graph, stratified demo và evaluator chung; GEPA bị loại khỏi run chính vì class bias. Lưu ý: retrieval trong engine hiện là weighted Jaccard trên code/call/guard, **không phải** BGE + BM25 + SimSBT đầy đủ như C1 lịch sử. | Có contract run Devign; chưa thấy contract result ReVeal. Đây là cấu hình V1 không GEPA, không phải tái triển khai đầy đủ C1–C4. |
| [`GRACE_V4_EnhancedV2_Contracted`](<./GRACE_V4_EnhancedV2_Contracted/>) — V2 contract trên nền V3 | Thêm C5–C8. Frozen Devign run hiện tại dùng `verbalized_slice` graph view và MMR, 2 demo mỗi lớp. Dùng lại target/Joern V3 nếu `REUSE_DATA_FROM_V3=True` và manifest/config khớp. GEPA không có trong cấu hình V2 lịch sử được báo cáo. | Có contract run Devign; chưa thấy contract result ReVeal. Chưa chứng minh đây là tái lập đầy đủ mọi chi tiết V2 lịch sử; retrieval ứng viên nền vẫn là Jaccard approximation của V3. |
| [`GRACE_V5_V1_GEPA_Contracted`](<./GRACE_V5_V1_GEPA_Contracted/>) — thử nghiệm V1 + GEPA theo contract | Thêm DSPy/GEPA và tách train/validation; test chỉ dùng sau tối ưu. Tuy nhiên retrieval vẫn là weighted Jaccard code/call/guard, và GEPA train input hiện chỉ có code, trong khi inference prompt còn graph + demos. Metric GEPA hiện là accuracy. | Có artifacts Devign và ReVeal, nhưng parse coverage thấp (xem bảng). **Chưa phải tái triển khai đầy đủ V1 C1–C4 và chưa đủ cơ sở kết luận cải tiến.** |
| [`GRACE-with-filters`](<./GRACE-with-filters/>) | Nhánh cascade: prefilter rủi ro → GRACE → reliability/calibration để quyết định giữ, lật hoặc chuyển xem xét. | Prototype/đang phát triển; chưa có contract result cuối. README riêng mô tả protocol và các bước. |
| [`Grace-with-filters-v2`](<./Grace-with-filters-v2/>) — Delta-GRACE | Hướng khác: truy hồi bằng cặp hàm trước/sau bản vá và bằng chứng guard–sink; không phải V6 hay bản CoT/GraphVerb. | Pipeline có notebook theo stage; chưa có kết quả test cuối theo contract được đưa vào bảng dưới. Xem README riêng để chạy. |

`Retrieval_Evaluation/` là tài liệu/công cụ đánh giá retrieval, không phải một phiên bản classifier. `runs/` chứa quản lý run; các bản GRACE cũ và output cũ được giữ để truy nguyên, không mặc nhiên dùng làm benchmark mới.

## Kết quả contract hiện có

Các metric chính dưới đây được đọc từ `metrics.json`. Confusion matrix ghi theo thứ tự **TP / TN / FP / FN**. Các metric của model được tính trên dự đoán hợp lệ; `coverage` và `invalid` cho biết phần dữ liệu bị loại khỏi quần thể metric đó. Vì vậy, đặc biệt với V5, không được đọc Accuracy/F1/MCC tách rời coverage.

| Run / dataset | N target / hợp lệ | Coverage | TP/TN/FP/FN | Accuracy | Precision | Recall | F1 | MCC | Balanced Acc. | Dự đoán dương | Invalid |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| V3 · Devign | 2732 / 2700 | 98.83% | 115 / 1359 / 101 / 1125 | 54.59% | 53.24% | 9.27% | 15.80% | 0.0433 | 51.18% | 8.00% | 1.17% |
| V4 · Devign | 2732 / 2732 | 100.00% | 30 / 1444 / 33 / 1225 | 53.95% | 47.62% | 2.39% | 4.55% | 0.0052 | 50.08% | 2.31% | 0.00% |
| V5 · Devign | 2732 / 681 | 24.93% | 84 / 291 / 65 / 241 | 55.07% | 56.38% | 25.85% | 35.44% | 0.0917 | 53.79% | 21.88% | 75.07% |
| V5 · ReVeal | 2274 / 604 | 26.56% | 15 / 467 / 83 / 39 | 79.80% | 15.31% | 27.78% | 19.74% | 0.0982 | 56.34% | 16.23% | 73.44% |

Hai đối chứng tầm thường (các giá trị tính trên đúng quần thể hợp lệ của run):

| Run | Đối chứng | TP/TN/FP/FN | Accuracy | Precision | Recall | F1 | MCC | Balanced Acc. | Dự đoán dương | Invalid |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| V3 · Devign | Luôn vulnerable | 1240/0/1460/0 | 45.93% | 45.93% | 100% | 62.94% | N/A | 50% | 100% | 0% |
| V3 · Devign | Luôn non-vulnerable | 0/1460/0/1240 | 54.07% | N/A | 0% | N/A | N/A | 50% | 0% | 0% |
| V4 · Devign | Luôn vulnerable | 1255/0/1477/0 | 45.94% | 45.94% | 100% | 62.95% | N/A | 50% | 100% | 0% |
| V4 · Devign | Luôn non-vulnerable | 0/1477/0/1255 | 54.06% | N/A | 0% | N/A | N/A | 50% | 0% | 0% |
| V5 · Devign | Luôn vulnerable | 325/0/356/0 | 47.72% | 47.72% | 100% | 64.61% | N/A | 50% | 100% | 0% |
| V5 · Devign | Luôn non-vulnerable | 0/356/0/325 | 52.28% | N/A | 0% | N/A | N/A | 50% | 0% | 0% |
| V5 · ReVeal | Luôn vulnerable | 54/0/550/0 | 8.94% | 8.94% | 100% | 16.41% | N/A | 50% | 100% | 0% |
| V5 · ReVeal | Luôn non-vulnerable | 0/550/0/54 | 91.06% | N/A | 0% | N/A | N/A | 50% | 0% | 0% |

`N/A` là metric không xác định, không phải 0. Hai đối chứng luôn dự đoán một lớp nên MCC không xác định.

Artifacts đầy đủ theo contract: [V3 Devign](<./GRACE_V3_EnhancedV1_Contracted/[src]/06_evaluation/output/v3_devign_test_full/metrics.json>), [V4 Devign](<./GRACE_V4_EnhancedV2_Contracted/[src]/06_evaluation/output/v4_devign_test_full/metrics.json>), [V5 Devign](<./GRACE_V5_V1_GEPA_Contracted/[src]/06_evaluation/output/v5_devign_test_full/metrics.json>), [V5 ReVeal](<./GRACE_V5_V1_GEPA_Contracted/[src]/06_evaluation/output/v5_reveal_test_full/metrics.json>). V5 chỉ có 24.93% coverage trên Devign và 26.56% trên ReVeal; metric của V5 là metric trên phần hợp lệ, không phải trên toàn bộ target. Cần kiểm tra/reparse raw responses và báo cáo coverage trước mọi so sánh. Các run V3/V4 hiện chỉ có metric contract Devign.

Các kết quả của Enhanced V1/V2 lịch sử trong báo cáo tổng hợp **không được chép vào bảng này**: chúng chưa được xác nhận bằng cùng contract, parser, cohort ID và chính sách invalid. Xem [báo cáo gửi thầy](<../REPORT_TO_TEACHER/bao_cao_tong_hop_GRACE_reimplementation.md>) để biết số liệu lịch sử và các giới hạn của chúng.

## Chạy các notebook

Mọi lệnh chạy project thực hiện trong **WSL Ubuntu**, dùng môi trường Linux phù hợp với requirements của từng nhánh. Trước inference cần có Joern Linux, Google ADC và các giá trị routing trong `Graduation-Project/.env`; không đưa credential vào notebook hoặc run config. Các pipeline V3–V5 dùng CPU cho xử lý local và gọi Vertex từ xa; không có stage cần Kaggle GPU.

### Enhanced V1 lịch sử — `Reveal_grace_enhanced`

Trong WSL, kích hoạt môi trường legacy đã cài đủ notebook dependencies, vào folder và chạy notebook chính. GEPA là bước riêng, có nhiều API calls:

```bash
cd /mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/Reveal_grace_enhanced
jupyter lab setup_and_run_wsl.ipynb
# Sau khi pipeline và dữ liệu đã sẵn sàng, nếu chủ ý chạy lại GEPA:
jupyter lab optimize_prompt_dspy.ipynb
```

Đây là quy trình lịch sử, không dùng để tạo kết quả contract mới.

### Enhanced V2 lịch sử — `GRACE_V2_CoT_GraphVerb`

```bash
cd /mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/GRACE_V2_CoT_GraphVerb
jupyter lab setup_and_run_wsl.ipynb
```

Notebook chạy pipeline legacy có checkpoint. Kết quả sinh ra không tự động tuân thủ contract; dùng khi cần tái kiểm tra lịch sử, không dùng để kết luận trực tiếp với V3–V5.

### V3 và V4 — contract notebooks

Chạy notebook trong đúng thư mục version, chọn kernel WSL có dependencies của version đó:

```bash
cd /mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/GRACE_V3_EnhancedV1_Contracted
jupyter lab '[notebooks]/run_full_v3.ipynb'

# V4, chạy riêng trong terminal WSL khác hoặc sau khi dừng notebook trước:
cd /mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/GRACE_V4_EnhancedV2_Contracted
jupyter lab '[notebooks]/run_full_v4.ipynb'
```

Mặc định notebook chọn YAML full-test Devign; để chạy ReVeal riêng, chọn `reveal_test_full.yaml` trong ô cấu hình notebook. Không sửa model, seed, parser, target limit hoặc metric trực tiếp trong code: các giá trị thí nghiệm đến từ YAML/contract. V4 mặc định `REUSE_DATA_FROM_V3=True`; chỉ dùng lại targets/graphs khi run manifest khớp. Đặt thành `False` nếu muốn tạo lại hai artifact đó.

### V5 — contract pipeline có GEPA

V5 có venv WSL riêng tại `/mnt/c/MY-FILES/.venv-grace-v5`:

```bash
source /mnt/c/MY-FILES/.venv-grace-v5/bin/activate
cd /mnt/c/MY-FILES/LAB-THAY-THO
jupyter lab 'Graduation-Project/GRACE_V5_V1_GEPA_Contracted/[notebooks]/run_full_v5.ipynb'
```

Chọn kernel `Python (GRACE V5)`. Chạy từ đầu sẽ chạy GEPA cho cả Devign và ReVeal rồi full test, có thể tốn nhiều lượt Vertex. Nếu GEPA đã hoàn tất và chỉ muốn tiếp tục/chạy lại test, chạy ô setup (`In[1]`) rồi ô full pipeline (`In[3]`); không chạy lại ô GEPA (`In[2]`) trừ khi chủ ý tối ưu prompt lại. Output/checkpoint nằm trong `[src]/00_gepa_optimization/` và từng stage `[src]/01...06...`.

### Các nhánh nghiên cứu chưa có kết quả contract cuối

- `Grace-with-filters-v2` (Delta-GRACE): bắt đầu bằng kiểm contract/parser, sau đó chạy notebooks theo stage trong `[src]`; xem [README riêng](<./Grace-with-filters-v2/README.md>). Không coi run card/preflight là kết quả inference.
- `GRACE-with-filters`: xem [README riêng](<./GRACE-with-filters/README.md>). Đây là hướng cascade/OOF; chưa có một full-test notebook đơn để báo cáo như V3–V5.
