# Kiểm tra quy trình Kaggle

## Cấu trúc và đóng gói

- Đã kiểm schema và biên dịch code của 42 notebook và 14 script khóa ngưỡng. Mỗi arm có đúng ba notebook và một script.
- Đã dựng ZIP và kernel staging cho cả validation và test của B1-full, B2-nolabel và B3. Bước khóa ngưỡng trong phép thử này đọc lại score validation lịch sử với metadata của bundle thử.
- Đã kiểm notebook B3 đọc đúng ZIP hoặc dữ liệu đã bung trong cây mount kiểu Kaggle. Phép thử này thay lệnh gọi worker bằng stub.

## Đối chiếu với run lịch sử

- [Manifest tham chiếu](historical_prompt_sets.json) lấy hash prompt theo ID từ 170.188 records thuộc 68 nhóm. So raw prompt theo từng nhóm đã khớp đủ 155.170 dòng của 62 nhóm. Với sáu nhóm B1-shuf test, đã kiểm 829 target Devign trên cả ba seed bằng bộ dựng từ CPG và thấy 0 lệch trong 2.487 prompt đó. Tài khoản Kaggle đang dùng nhận 403 khi đọc hai dataset lưu bundle test B1-shuf.
- Đã dựng lại và khớp toàn bộ prompt test của B1-full, B3, B3-swap và B3-flip từ dữ liệu nguồn. B2, B2-flip, B2-rep, B2-nolabel và B2-labelonly khớp cả validation và test khi ghép từ B2 reference đã chốt donor. B3-swap và B3-flip chưa có validation lịch sử để đối chiếu.
- Công thức score khớp logprob lịch sử với dung sai `1e-12` trên 170.188 records. Worker mới cho kết quả cùng giá trị với 5 worker đã chạy khi nhận cùng 102 bộ logits kiểm tra.
- Ngưỡng tính từ score validation lịch sử khớp bộ khóa này. Đã thử trường hợp ngưỡng khác và xác nhận file khóa giữ nguyên từng byte. B0/B1 dùng ngưỡng hiệu chỉnh ngày 13/11. Giá trị prereg của bốn nhóm này nằm riêng trong phần nguồn của [thresholds.json](../../thresholds.json).

Việc đối chiếu trên xác nhận raw prompt, cách tính score từ logits và cách khóa ngưỡng. Cần một lượt inference GPU từ notebook mới để so score và logprob đầu ra với run tham chiếu. Dùng [compare_output.py](compare_output.py) sau khi tải kết quả Kaggle.
