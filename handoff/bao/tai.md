# Nộp bài đồng thời trên một máy

**VI** · Với 80 lượt nộp đồng thời trên máy thử, đề 22 câu có khóa và AI giả, P95 để nhận điểm bài lớp là 1,26 giây. Với chấm nền, P95 đến biên nhận là 1,54 giây và đến khi thấy điểm là 3,55 giây khi hỏi cách 2 giây. Cả 9 lần thử ở ba mức tải lưu đủ 1.170 bài và 25.740 câu trả lời.

**EN** · With 80 concurrent submissions on one local machine, a keyed 22-question paper and simulated AI, the class worksheet returned scores in 1.26 s at P95. For background grading, P95 was 1.54 s to acknowledgement and 3.55 s to see the score with two-second polling. All 1,170 submissions and 25,740 answers were saved across nine runs at three load levels.

Mỗi hàng gộp 3 đợt, mỗi đợt N người mới. Hai cột thời gian ghi **P50 / P95 / tối đa** từ lúc gửi, tính bằng ms. CPU ghi theo từng đợt. Tỷ lệ lỗi HTTP, hết giờ và sai lệch qua các phép kiểm dưới đây đều là 0%.

| Luồng API | N | Biên nhận | Có điểm | Lưu/gửi | Câu lưu | CPU (%) | RSS đỉnh (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Cờ guest | 10 | Cùng lúc | 137,3 / 223,4 / 253,9 | 30/30 | 660 | 85,3 / 62,8 / 57,1 | 166,7 |
| Bài lớp | 10 | Cùng lúc | 93,0 / 225,8 / 273,5 | 30/30 | 660 | 39,2 / 25,5 / 49,7 | 171,0 |
| Chấm nền | 10 | 44,2 / 125,7 / 138,7 | 2048,4 / 2130,2 / 2144,2 | 30/30 | 660 | 11,7 / 10,5 / 11,0 | 179,9 |
| Cờ guest | 40 | Cùng lúc | 484,1 / 1046,9 / 1345,2 | 120/120 | 2640 | 55,5 / 52,3 / 34,8 | 201,6 |
| Bài lớp | 40 | Cùng lúc | 377,3 / 959,6 / 1266,6 | 120/120 | 2640 | 65,5 / 41,9 / 40,9 | 197,8 |
| Chấm nền | 40 | 299,6 / 669,5 / 781,2 | 2308,1 / 2678,2 / 2790,8 | 120/120 | 2640 | 61,0 / 53,4 / 46,5 | 224,9 |
| Cờ guest | 80 | Cùng lúc | 1107,0 / 1701,2 / 2298,8 | 240/240 | 5280 | 69,0 / 55,7 / 57,1 | 204,7 |
| Bài lớp | 80 | Cùng lúc | 646,9 / 1260,2 / 1747,4 | 240/240 | 5280 | 62,2 / 71,3 / 40,6 | 202,2 |
| Chấm nền | 80 | 687,0 / 1540,0 / 1578,6 | 2732,2 / 3551,0 / 4639,7 | 240/240 | 5280 | 61,7 / 67,7 / 67,8 | 230,0 |

## Cách đo và giới hạn

- Đo 11h54–11h56 ngày 02/01/2027, giờ Việt Nam. Đo trước khi có các bản vá cuối về xóa tài khoản và khôi phục, bằng [mã đo này](../../backend/benchmarks/load/run.py). Linux 7.3.8, i5-13500HX 20 luồng, RAM 15.702 MiB, NVMe, Python 3.12.13, Uvicorn 0.58.0 một worker, SQLite 3.53.1 WAL. Docker dùng Python 3.14.
- Máy khách chạy ở tiến trình riêng, gửi HTTP qua `127.0.0.1`. Cờ `guest=true` dùng `mode=exam`, khác bài đầu vào khách 6 hoặc 16 câu trên giao diện. Bài lớp và cờ guest chấm bằng khóa. Chấm nền giả lập 25 ms cho một câu sai và giả lập chẩn đoán. Hỏi điểm theo mã lượt sau mỗi 2 giây như giao diện. Tắt bổ sung kho, thay Clerk, chặn kết nối ra ngoài. Chưa đo Internet, máy triển khai hoặc AI thật.
- Đề Toán 2026, câu I.1 chọn B thay A. So từng đáp án, đúng/sai từng ý, điểm và điểm tối đa trong SQLite, tổng 9,75/10. Câu III.5 [chủ ý nằm ngoài đồ thị](../../backend/scripts/bank_coverage.py#L11), vẫn có điểm. Chỉ bản giao lớp dùng nhãn tạm `BANG_THONG_KE`.
- Mỗi lần chạy loại khỏi bảng một bài làm nóng và hai mã thử gửi lại khi đang xử lý, đồng thời và sau khi lưu. Mỗi mã chỉ tạo một lịch sử. Sau khi xóa lịch sử và tiến độ trong bản tạm, nộp lại tuần tự cho tiến độ khớp từng dòng. Mỗi người có số dòng tiến độ / lịch sử tuần / lỗi là 41/20/0 với cờ guest, 43/42/0 với lớp và 41/20/1 với chấm nền.
- [Dữ liệu gốc](tai.jsonl) lưu từng cặp thời gian trong `samples_ms`. Phân vị lấy vị trí ⌈p × 3N⌉ sau sắp xếp. CPU là thời gian xử lý của Uvicorn chia cho độ dài đợt kể cả lúc chờ hỏi điểm. RSS lấy mẫu khoảng 25 ms tới hết kiểm tuần tự. Máy dùng chung, tải một phút trước đợt 3,13–4,11, RAM máy tối đa 51,6%.

Từ gốc kho trên Linux, dùng Python backend và cổng 8150 trống. Dừng nếu sai dữ liệu, RAM trên 80% hoặc tải một phút đạt số luồng CPU. Có thể đổi chu kỳ bằng `--poll-seconds`.

```sh
set -e
for n in 10 40 80; do
    for flow in guest-key class signed; do
        python backend/benchmarks/load/run.py "$flow" "$n"
    done
done
```
