# Hướng dẫn dùng bản ghép AI, lớp học và PR #43

Đọc trang này trước khi dùng các tài liệu B8–B14. Số liệu trên các trang cũ thuộc bản Bảo bàn giao ở `9220510`. Các phép đo hiệu năng trên Linux và biên bản diễn tập trên đó chưa được lặp lại nguyên cấu hình cho bản ghép.

## Chọn nội dung cho buổi demo

- Hai đề khách tĩnh có 16 câu đầu vào và 6 câu kiểm tra chặng. Đề đầu vào giữ đủ 16 trạm. Các câu hiển thị đều thuộc nhóm được chọn dùng thử nội bộ trong [bảng kiểm](cau_demo.csv). Mười câu mới do AI hỗ trợ biên soạn để lấp các trạm thiếu, đang chờ người chuyên môn duyệt. Sáu ảnh đi cùng đề khách cũ đã rút khỏi thư mục công khai. Dữ liệu gốc vẫn giữ trong kho.
- Khi đăng nhập, chọn **Đề demo tự soạn: Chữa lỗi theo bước** gồm 4 câu. Ở II.1c, hỏi học sinh đã đặt tử và mẫu thế nào. Kết quả 3 có thể xuất phát từ viết ngược công thức hoặc chia ngược sau khi đã thay đúng. Kết quả đúng là 1/3. Với câu luyện III.4, phân biệt hoành độ 3 với giá trị nhỏ nhất cần điền là −54.
- 17 cặp trong [bảng đối chiếu](pairs.csv) gồm 11 câu nguồn và 11 câu đích riêng biệt. Tất cả còn ở trạng thái `pending_teacher_review`. Có thể có bài khác được bộ chọn ưu tiên. Kiểm tra đáp án bằng mã chưa xác nhận học sinh sẽ tự sửa được lỗi.
- Kho gồm 289 dòng và 433 liên kết câu – kiến thức. Bảng kiểm bao phủ 136 dòng, trong đó 42 câu dùng thử, 56 câu tạm loại và 38 câu loại. **94 câu đang giữ lại trong kho chưa xác nhận quyền sử dụng**. Chúng đã được loại khỏi hai đề khách tĩnh. Luồng đăng nhập và sinh đề từ kho đầy đủ vẫn cần kiểm soát nguồn trước khi mở rộng. Không công bố toàn bộ kho dựa trên bảng kiểm này.

## Tái tạo và kiểm tra

Chạy từ thư mục gốc bằng môi trường Python của backend có SymPy và cấu hình thử cách ly. Chạy lệnh tạo đề trên bản sao vì lệnh này ghi hai tệp JSON.

```text
cd backend
python -m scripts.guest_exams
python -m pytest -q tests/units/unit_test_guest_papers.py
cd ..
python handoff/bao/kiem_cau.py
```

Khi chạy trong container, giữ cấu trúc thư mục gốc và gắn cả `handoff/bao/cau_demo.csv`, `handoff/bao/nhan_goi_y.sql`, thư mục `artifacts` và `frontend/public/guest` vào đúng vị trí tương đối. Tệp CSV phục vụ bước tạo đề, hai tệp JSON được phục vụ tĩnh. Nếu sai cột, thiếu ô, có câu trùng, bị giữ lại hoặc thiếu khóa, dừng để sửa nguồn. Không tự bù bằng câu ngoài.

## Cập nhật bản đang chạy

Workflow backend chỉ đồng bộ mã dịch vụ. Cần bàn giao kho, dữ liệu kèm theo, đề khách và các liên kết cùng phiên bản. **Không chép đè `learner.db` hoặc `history.db` của người dùng bằng tệp trong Git.**

1. Dừng ghi và [sao lưu, thử phục hồi](dung_va_khoi_phuc.md) vào thư mục riêng. Giữ bản cũ của ứng dụng, nguồn câu và frontend. Chụp lại số dòng của các bảng lịch sử và tiến độ.
2. Trên bản sao, đối chiếu kho hiện có với phiên bản gốc. Nếu có nội dung phát sinh riêng, hợp nhất theo ID và rà xung đột trước. Khi kho mới có đủ các ID nguồn và đích, áp dụng [nhan_goi_y.sql](nhan_goi_y.sql) lên bản sao của `learner/learner.db`. Script thêm tối đa 27 liên kết cho 25 câu, gồm 17 liên kết của PR và 10 liên kết bổ sung. Chạy lại không nhân đôi.
3. Kiểm tra tính toàn vẹn SQLite, giữ đủ dữ liệu người học, thử mở hai đề và kiểm tra bài luyện. Nếu có sai lệch thì dừng, khôi phục trọn bộ phiên bản cũ từ bản sao lưu. Chỉ thay bản đang chạy sau khi người vận hành phê duyệt.
