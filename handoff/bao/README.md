# Bàn giao của Bảo · B8 đến B14

> **Bản ghép sau PR #43** dùng [hướng dẫn cập nhật](tich_hop.md). Các số liệu bên dưới được giữ theo bản bàn giao gốc của Bảo.

**Nhánh** `feat/math-quality-deployment`, nền `a04a071` của `integration/classroom-feedback`. SHA chốt là đầu nhánh ghi trong PR. Nếu có sự cố, quay về `a04a071`.

**Chưa có câu hay cặp nào được giáo viên duyệt.** Cả 17 cặp đang ở trạng thái `pending_teacher_review`.

## Đã làm

| Việc | Kết quả | Tài liệu |
|---|---|---|
| B8 · Câu demo | Soát 126 câu. 32 câu do nhóm soạn dùng thử được, 94 câu từ đề đã công bố tạm loại vì chưa xác nhận quyền sử dụng. Sửa chữ, bảng, hình ở 41 câu | [cau_demo.md](cau_demo.md), [cau_demo.csv](cau_demo.csv) |
| B9, B10 · Câu luyện | Thêm 11 câu luyện và một đề demo 4 câu, đều tự soạn. 17 cặp lỗi và câu luyện. Lặp lại lỗi cũ sẽ ra đáp án khác | [pairs.csv](pairs.csv) |
| B11 · Dựng, khôi phục | Khóa phiên bản gói, công cụ sao lưu và khôi phục, kiểm sức khỏe. Đã diễn tập trên bản sao | [dung_va_khoi_phuc.md](dung_va_khoi_phuc.md), [dien_tap.md](dien_tap.md) |
| B12 · Tải | 80 lượt nộp cùng lúc, P95 nhận điểm bài lớp 1,26 giây. Lưu đủ 1.170/1.170 bài, gửi lại không tạo bài trùng | [tai.md](tai.md) |
| B13 · Riêng tư | Bảng dữ liệu đi đâu và cách xóa. Xóa tài khoản dọn cả nhãn lớp, tiến độ và tác vụ đang chờ | [quyen_rieng_tu.md](quyen_rieng_tu.md) |
| B14 · Chi phí | 10.000 học sinh khoảng 21,9 triệu đồng/tháng ở mức cơ sở, chưa gồm phí thu tiền, thuế, tiếp thị và công duyệt câu | [du_toan.md](du_toan.md) |

Mở đầu demo bằng đề **“Đề demo tự soạn: Chữa lỗi theo bước”**, câu II.1 ý c.

## Đã thử

| Lệnh | Kết quả |
|---|---|
| `cd backend && python -m pytest -q tests/units` | 510 đạt, 0 trượt, 0 bỏ qua |
| `cd frontend && npm run typecheck`, rồi `node --test` các tệp `*.test.ts` | 46 đạt, 0 trượt, 0 bỏ qua |
| `npm run build:worker`, `docker build backend` | Đạt |
| `python handoff/bao/kiem_cau.py` | 126 câu, tính lại 57 câu bằng mã, 88 khóa khớp, 38 câu còn trống khóa |
| `python -m pytest -q handoff/bao/test_du_toan.py backend/benchmarks/load/test_run.py` | 12 đạt |
| `python handoff/bao/du_toan.py --check`, `python handoff/bao/do_prompt.py --check` | Khớp bảng đã ghi |
| Trình duyệt: phòng thi, luyện tập | 14 đạt, 0 trượt |
| Ghép thử với `feat/ai-diagnosis-v2` tại `294a331` | Không xung đột, 600 backend và 72 frontend đạt |

## Chạy lại phép đo 406 cặp

Trên đúng 406 liên kết câu và kiến thức của `a04a071`, số liên kết tìm được câu luyện tăng từ 206 lên 218. Phép đo này chỉ cho biết có câu để giao, chưa đo câu đó có đúng lỗi hay không. Chẩn đoán được giả lập với ba loại lỗi `wrong_formula`, `calculation_error`, `wrong_condition`.

- **Thêm 11 câu luyện:** `700d6665`, `98664938`, `6d233635`, `adcd6370`, `38558e16`, `615dc1ef`, `b1381aaf`, `f11fdc59`, `7c5cd9da`, `839efd7b`, `833d5880`.
- **Thêm 4 câu đề demo:** `a8ba70a3`, `5610ef1c`, `c90148e7`, `596294bb`.
- **Sửa 41 câu:** `4fb8a5fd`, `f0736a66`, `6699e5f2`, `087b8238`, `b0916c34`, `65eb1c1b`, `069c89f0`, `0c76ef52`, `e916bcec`, `2789f17b`, `41b35b92`, `3258703d`, `5bee2f67`, `9a7b5f54`, `e600e6c4`, `b1ea8601`, `2f787d7d`, `9baa9d25`, `0849662c`, `5d4c15f2`, `b671e7b8`, `7bd014e1`, `736efe4a`, `00493b9d`, `08e296bd`, `7610f1cf`, `8d7aca18`, `d74b1c54`, `19ed09d1`, `94ce32e9`, `a0b16663`, `df393b45`, `4950f276`, `7e6b56c3`, `5b292998`, `1b7d8146`, `b759ca80`, `2a01593e`, `c805a3cd`, `b29c21a9`, `be833760`.

Cả 264 ID cũ còn nguyên và đúng thứ tự. Nhãn cũ không đổi, chỉ thêm 17 nhãn cho 15 câu mới. `artifacts/practice_pairs.csv` chỉ chứa mã câu, kiến thức, loại lỗi và trạng thái duyệt, không chứa đáp án. Bộ chọn ở `feat/ai-diagnosis-v2` chỉ ưu tiên cặp `teacher_verified`. Khi chưa duyệt, nó đã tự chọn đúng 15/17 cặp.

## Phần giả lập

AI, Clerk, SmartVoice, SmartReader và OCR đều là bản giả. Tài khoản, lớp, bài làm và âm thanh đều tự tạo. Chưa gọi dịch vụ tính phí, chưa thử trên máy chủ thật, HTTPS hay sau khi mất điện. Số đo tải thuộc một máy cá nhân.

## Còn vướng

- 94 câu từ đề đã công bố chưa xác nhận quyền sử dụng.
- Giáo viên cần đối chiếu Tiền Giang 2024 câu 20, 24, 46, 50, An Giang 2025 câu III.4 và Nhữ Văn Lan câu III.6. Câu cuối in đáp án 40 m nhưng có đường đi 38 m. Câu này đang để trống khóa.
- Chưa có thời hạn lưu dữ liệu chính thức từ nhà cung cấp.
- Chưa có phép đo với AI thật, SmartVoice thật hay học sinh thật.

## Cần người khác làm

- **Giáo viên:** duyệt 17 cặp trong `pairs.csv`. Sau đó đổi trạng thái thành `teacher_verified` ở cả `pairs.csv` và `artifacts/practice_pairs.csv`.
- **Người làm AI:** chạy lại 406 cặp với danh sách ID trên. Không đổi `feedback.py`, `review-feedback.tsx` hay hợp đồng API.
- **Phúc:** ghép vào `integration/classroom-feedback`. Nhánh `refine` đã đi tiếp và xung đột với nền này ở một số tệp, phần lớn có sẵn từ `a04a071`.
- **Người triển khai:** sao lưu theo [hướng dẫn](dung_va_khoi_phuc.md) trước. Workflow chỉ đồng bộ `backend/`, nên phải đưa kho câu và hình lên riêng. Thêm nhãn bằng `save_tags`. **Không chép đè `learner.db`** vì tệp này chứa cả tiến độ học sinh.
