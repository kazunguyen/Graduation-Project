# CPG recovery, 2026-10-13

## Vì sao các lượt Joern cũ chưa đủ

- Devign validation: manifest `Devign/Code-CPG/devign_validation_reextracted/reextraction_manifest.json` ghi `/opt/joern`, 2604/2604 graph empty, node/edge coverage 0 và `ready_for_graph_claim=false`. Dòng graph thực tế ghi `Joern export completed but parser found no nodes or edges`. Hàm `export_one` trong notebook cũ không đưa `source_cpg` vào dict kết quả; đã sửa để các lượt sau lưu cả binary/PDG path.
- Kiểm kê đúng card theo hash record ID chỉ tìm được một binary Devign validation có `target.c` khớp code hash. Điều này không chứng minh mọi binary ở mọi thư mục đều đã mất; chỉ xác nhận index không trỏ đến chúng và card được biết chỉ khôi phục được một mẫu.
- Devign test là lượt khác, dùng Joern ở `/home/yungn/tools/joern/y/joern-cli`, có 2732 đường dẫn; manifest PDG cũ có 120 mẫu empty. Whole CPG có thể khác PDG nên không gán 120 mẫu này là không thể phân tích.
- ReVeal test: index có 2274 đường dẫn, manifest PDG ghi 2045 exported và 229 empty; repair attempt 229, repair success 0. Chưa xác định nguyên nhân riêng của từng mẫu empty nên không kết luận do bản chất code.
- ReVeal validation canonical 2273 mẫu chưa có index CPG trước đó tại adapter baseline. Chạy test không tự tạo validation cache.

## Lượt xuất mới

`run_cpg_exports.py start` xuất validation Devign rồi ReVeal, một worker, JVM heap tối đa 2 GB. Tự đợi khi notebook đang giữ khóa shared pipeline; không gọi CodeT5/Vertex. Theo dõi bằng `run_cpg_exports.py status` và `runs/cpg_export_status.json`.

Stage `export-cpgs` kiểm tra dữ liệu canonical, tái sử dụng binary chỉ khi source bytes khớp; nếu binary Joern cũ không export được bằng bundle hiện tại thì parse lại exact source vào cache mới. Xuất whole CPG GraphML, AST preorder SimSBT; feature lossless nén theo code SHA. Source/binary/feature SHA và node/edge counts được ghi checkpoint vào `shared_cache/cpg_sources/<dataset>_validation.jsonl`. Baseline Code/Paper đọc chung provenance này, không ghép theo vị trí dòng. Graph không có function AST vẫn được ghi trung thực và giữ target.

Manifest hoàn tất nằm ở `<dataset>/validation/cpg_export_manifest.json`. Tiến trình đang chạy hoặc đang đợi không phải kết quả hoàn tất. Các artifact, metric và manifest lịch sử giữ nguyên.

## Chuyển Joern scratch sang WSL native (2026-10-13)

Input `target.c`, binary tạm và GraphML của các mẫu mới được xử lý tại `/home/yungn/grace-cpg-work/<code_sha256>/`; có thể đổi bằng `GRACE_JOERN_WORK_DIR`. Tool Joern cũng nằm trên filesystem Linux. GraphML xuất mỗi attempt vào thư mục riêng để không nhận nhầm output dang dở. Binary và feature nén hoàn tất được copy/ghi về shared cache của project, hash bản copy được kiểm tra trước khi publish provenance. Các cache hoàn tất trước chuyển đổi được dùng lại nguyên trạng; không xóa checkpoint cũ.

Lượt cũ được dừng chủ đích bằng SIGINT cả process group; `KeyboardInterrupt` trong log tại mốc chuyển đổi là do thao tác này. Worker mới có PID/start time riêng. Tốc độ cần đo trên batch mới thực sự chạy Joern, không dùng batch đọc lại cache để ước tính. Không chuyển dữ liệu lên Kaggle trong lần này.

Đã xác minh sau migration: 5 artifact mới đều có scratch thực sự ở filesystem khác `/mnt/c`, source CPG durable khớp hash. Tại checkpoint 55/2604, cả 55 graph exported; batch 5 mẫu mới mất 44.684 giây (~8.94 giây/mẫu). Batch trước đó nhanh hơn có thể chứa cache nên không dùng để claim tăng tốc. Chưa đo đủ để chốt ETA mới.
