# Chọn câu cho bản demo Toán 12

> **Bản ghép sau PR #43** dùng [hướng dẫn cập nhật](tich_hop.md). Các số liệu bên dưới được giữ theo bản bàn giao gốc của Bảo.

**Mở “Đề demo tự soạn: Chữa lỗi theo bước”** (`tu-soan://de-demo-chua-loi-01`). Bốn câu này đủ để diễn tập cả lượt làm sai và lượt luyện lại mà không cần mở đề đã công bố.

Nên bắt đầu ở **II.1, ý c**. Học sinh tính ra 3 khi đảo tử và mẫu. Thay tọa độ vào phương trình mặt phẳng được tử số 1, độ dài pháp tuyến là 3, nên khoảng cách đúng là 1/3. Nếu sai công thức, cho làm `700d6665` (đúng C, đảo ngược chọn A). Nếu sai phép chia, dùng `7c5cd9da` (đúng 0,2, đảo ngược được 5).

| Câu trong đề demo | Khóa | Bước cần kiểm | Câu luyện tương ứng |
| --- | --- | --- | --- |
| I.1 · `a8ba70a3` | A | So sánh cả điểm trong đoạn. Giá trị nhỏ nhất là −128 tại 4. | `833d5880` −15, `98664938` B, `615dc1ef` ĐSĐS |
| I.2 · `5610ef1c` | B | Đạo hàm không đổi dấu ở nghiệm kép 0. Chỉ −1 và 3 cho cực trị. | `38558e16` ĐSSĐ |
| II.1 · `c90148e7` | ĐĐSĐ | Khoảng cách từ điểm đến mặt phẳng. | `700d6665` C, `7c5cd9da` 0,2 |
| II.2 · `596294bb` | ĐĐSĐ | Ý c dùng 30/50, ý d dùng 30/100. | `b1381aaf` 0,2 |

## Các câu tự soạn khác

Có **32 câu dùng thử** gồm 4 câu trong đề, 11 câu luyện từ `generated://cau-tu-soan-chua-loi` và 17 câu cũ. Bảy câu luyện trong bảng trên đã ghép với đề demo. Bốn câu còn lại dùng riêng theo chủ đề. [Danh sách cặp](pairs.csv) ghi bước sai và kết quả nếu lặp lỗi. Các câu vẫn chờ giáo viên duyệt.

| Nội dung | Đầu mã và đáp án |
| --- | --- |
| Bốn câu luyện khác | `f11fdc59` 4 (mặt phẳng tọa độ), `839efd7b` −54 (dấu của hiệu), `adcd6370` ĐSĐS (điều kiện lũy thừa), `6d233635` B (nguyên hàm) |
| Hình không gian | `8d7aca18` A, `c5b870d8` ĐSĐS, `8e7ad1c6` ĐĐSS |
| Cực trị và điểm tới hạn | `734d7b1d` SĐĐĐ, `b54f976e` ĐĐSS, `08e296bd` B, `7610f1cf` 2, `94ce32e9` 2, `df393b45` 2 |
| Đọc bảng biến thiên | `d74b1c54` B, `19ed09d1` ĐĐSĐ, `a0b16663` B, `062830bb` D, `54b9b78f` SĐĐĐ, `4827ce7d` ĐSSĐ |
| Vận tốc tức thời | `4950f276` 2, `7e6b56c3` A |

## Các câu chưa dùng để chấm demo

Cả 94 câu của các đề đã công bố đều chưa xác nhận quyền sử dụng. Trong [bảng kiểm 126 câu](cau_demo.csv), **56 câu tạm loại** đã có khóa, **38 câu loại** còn trống khóa. Trong số đó 37 câu thiếu lời giải. Phan Chu Trinh 33 đã sửa lời giải về khoảng (0,1) và vẫn để trống khóa. Câu 37 đã khôi phục bình phương của logarit, nên đáp án tự tính là B.

- Giữ nguyên cách đặt ngoặc trong Tiền Giang 20, 24, 46 và 50 để giáo viên xác nhận. Lời giải câu 46 dùng cách nhóm đang có trong kho. Riêng câu 50, hai cách nhóm cho A hoặc C.
- An Giang III.4 có kết quả tính từ dữ kiện khác đáp án trang 5. Chờ đối chiếu đính chính.
- Nhữ Văn Lan III.6 (`b759ca80`, mã 132) ghi đơn vị tích hai khoảng cách là m. Kho ghi m² và nêu rõ khoảng cách tới hai đường thẳng. **Đáp án trang 10 ghi 40 m, nhưng đã có đường đi dài 38 m.** Chọn A làm gốc, AB nằm ngang và AD thẳng đứng. Với E(24, 26), tích khoảng cách là 24 × 50/√2 = 600√2. Chọn M(0, 26) và F(24, 40) thì ME + EF = 24 + 14 = 38. Giá trị nhỏ nhất là 40√6 − 60, làm tròn được 38. Giữ trống khóa, chờ giáo viên đối chiếu.

## Những gì đã đổi trong kho

Giữ nguyên thứ tự và 279 ID, trong đó có 15 câu mới ở hai nguồn tự soạn trên. Sửa 10 câu cũ của nhóm và 31 câu từ đề đã công bố. Cả 279 dấu vân tay đều khác nhau và khớp với nội dung. Không đổi khóa đề đã công bố. Tám lời giải mới đưa số câu có khóa trong kho từ 133 lên 141.

| Phần kiểm | Kết quả |
| --- | --- |
| Đề khách | Giữ thứ tự, ID và khóa. Đề chặng sửa ô 1 và 4. Đề đầu vào sửa ô 3, 6, 11 và 16. Nếu cần mở riêng câu nhóm soạn, dùng ô 1, 2, 4 của đề chặng hoặc ô 2, 16 của đề đầu vào. |
| Câu có khóa trên lộ trình | Tập 1, trạm 1 từ 19 lên 24 nhờ `7610f1cf`, `94ce32e9`, `a0b16663`, `d74b1c54`, `df393b45`. Riêng `a0b16663` cũng tăng trạm 2 từ 16 lên 17, trạm 5 từ 4 lên 5. Hợp của chương 1 từ 36 lên 41. Ba khóa `8d7aca18`, `4950f276`, `7e6b56c3` không thêm câu vào trạm lớp 12. |
| Đề sinh từ lộ trình | Bài đầu vào lần đầu và lần làm lại đầu tiên không đổi với cả giới hạn mặc định (lấy được 16 câu) và cấu hình thử (2 câu). Từ trước đợt sửa, bộ 16 câu sinh tự động đã có `596294bb` thay cho `8aed2a80` của bản khách. |
| Làm lại trạm 1 | Mô phỏng qua trạm bốn ngày liên tiếp từ đầu lộ trình. Ba lượt đầu giống bản cũ. Lượt bốn có `7610f1cf` và `94ce32e9` thay cho `08e296bd` và `062830bb`. Lựa chọn phụ thuộc lịch sử từng người. |
| Kết quả cũ | Trên bản sao dữ liệu, `outcome_of` cho cùng kết quả với cả 10.240 tổ hợp đúng/sai của hai đề 11 và 13 câu trong `earlier_path.json`. Kiểm thêm trạm hiện tại khi có và chưa có kết quả lưu cho 28 trường hợp (đúng hết, sai hết, sai từng câu). Không có thay đổi. |

## Hiển thị

Mỗi cỡ màn hình 390 và 1366 px đã mở 126 câu, 22 lượt khách và 89 lời giải trên Chromium. Bảy bảng biến thiên đã sửa vừa màn hình điện thoại. Còn 11 câu khác phải cuộn ngang bảng ở 390 px, ghi trong cột `display_ok`. Hình ở câu III.3 năm 2026 vẫn nhỏ trên điện thoại.

## Kiểm lại

Từ gốc dự án, chạy `python handoff/bao/kiem_cau.py` trong môi trường backend để kiểm danh sách, khóa, dấu vân tay, bản khách và tính lại 57 câu. Bộ kiểm thử `backend/tests/units/unit_test_practice_pairs.py` kiểm riêng 15 câu tự soạn mới.
