# MASTER THPT · Biên bản diễn tập ngày 02/01/2027

**Bản bàn giao đã phục hồi đủ ba tệp và giữ được lượt thử.** Khi ép lỗi cả lúc thay tệp lẫn hoàn tác, bản cũ vẫn còn và API từ chối mở. Phép quay lui có chấm điểm bên dưới thuộc bản B11 trước đó. Xem [lệnh vận hành](dung_va_khoi_phuc.md).

## Kiểm lại trên bản bàn giao

Linux x86-64, Docker 29.10.2, Compose 5.8.1, Python 3.14.10 trên máy, 3.14.11 trong image, uv 0.14.0. Dùng cấu hình giả và dữ liệu riêng. Cần mạng để lấy gói, image và phông chữ. Chạy kiểm thử trong image với `--network none`.

| Kiểm tra | Kết quả |
|---|---|
| Clone sạch, `docker build`, `uv pip freeze --system --exclude pip` | Khớp 74 phiên bản. Tạo cấu hình lần hai giữ nguyên hai tệp đã có |
| `tests/units` trong image | 509 đạt. Gắn mẫu môi trường, bảng cặp câu và đề khách. Chỉ bỏ `PLACEMENT_QUESTIONS` khỏi cấu hình thử |
| `python -m scripts.bank_coverage` và `python scripts/healthcheck.py` | 279 câu, 260/260 câu đủ điều kiện có nhãn, 423 liên kết. `GET /docs` trả 200. Lịch sử chưa đăng nhập trả 403 |
| `snapshot.py backup`, `snapshot.py verify`, `snapshot.py restore` vào thư mục mới rồi `snapshot.py restore … --replace` | `cmp` khớp ba tệp. Khởi động lại đọc được một lượt mẫu. Đổi một dòng khiến phép so sánh trả lỗi. Kiểm trong image từ chối câu thiếu trường hoặc ID trùng |
| Dừng tiến trình ngay sau lần đổi tên đầu | Có dấu `.restore-in-progress`. Kiểm sức khỏe và nạp API đều dừng, không tạo lịch sử trống |
| Đổi quyền thư mục lịch sử thành 0500 sau khi tách tệp | Cả hai lần đổi tên về đích đều thất bại. `.restore-rescue/old-history.db` khớp từng byte và giữ hồ sơ mới hơn bản sao. Khi còn WAL, phải giữ cả tệp chính và WAL cùng đợt |
| Phục hồi bản sao có trước một yêu cầu xóa | Áp dụng lại `delete_user_history` hai lần trên bản thử. Hồ sơ, lịch sử và tiến độ chỉ còn tài khoản đối chứng |

Không mở lại dịch vụ khi còn dấu phục hồi. Giữ cả thư mục dữ liệu lẫn bản cứu hộ. Kiểm danh sách xóa tài khoản kể từ mốc sao lưu trước khi nhận bài.

## Lần quay lui từ B11 về bản nền

- B11 là bản dựng trung gian chưa gồm bản vá khôi phục, bản nền `a04a0718a04ab829aa00f13bbc1df5b9615a5d70`. Bản nền chưa khóa phiên bản gói.
- Một lượt diễn tập trên dữ liệu nhỏ mất **19,622 giây**, ngoài thời gian dựng và kiểm thử. Dùng `time` và `time.perf_counter()`. Mỗi mốc là một lần đo.
- Dùng `docker run`, một tiến trình Uvicorn, cổng cục bộ 8120 và 3120. Thay Clerk trong bộ nhớ, chặn mạng đi ra từ Python. Tạo câu `b11-q` bằng `Item`, gắn nhãn bằng `save_tags`, kiểm khóa bằng `key_evaluation`. Khoảng cách từ A(0, 0, 5) đến mặt phẳng z = 0 bằng 5.

| Thao tác | Giây | Quan sát |
|---|---:|---|
| `git clone --local --no-checkout` và lấy SHA | 0,049 + 0,234 | Bản sao sạch |
| `git archive a04a071` rồi `docker build` | 0,231 + 23,999 | 410 kiểm thử đạt. Thử riêng `git archive "$OLD:backend"` mất 19,766 giây khi dựng |
| Dựng có digest, `uv pip check`, dựng B11 có bộ đệm và `docker build --no-cache` | 14,013 / 0,260 / 12,523 | 74 phiên bản khớp |
| `python -m pytest -q -n 4 -p no:cacheprovider` | 11,05 / 10,79 | 442 đạt cả hai lần. `test-backend.sh` trên Python 3.12.13 kiểm riêng 116 ca trong 3,65 giây |
| `npm ci --no-audit --no-fund`, `npm run build` | 2,098 + 15,866 | Node 24.24.0, npm 11.21.3, Next.js 14.2.35 |
| `npm run typecheck`, `node --test` | 1,209 + 0,368 | Đạt kiểm tra kiểu và 45 ca |
| `POST /api/exams/submit` và đọc lại | 0,048 | Bài khách 10/10. Trang chủ 200, proxy trả đúng bài |
| Sao lưu và kiểm sau khi dừng ghi | 0,083 + 0,056 | Xóa ba tệp thử, để lại sáu tệp phụ giả. Phục hồi thường từ chối, mã thoát 1 |
| Phục hồi có `--replace` | 0,056 | Sáu tệp phụ đã được dọn. Số hàng và mã băm khớp |
| Mở lại B11 rồi mở bản nền | 4,492 / 4,865 | Cả hai trả đúng bài. Gửi lại vẫn một lượt |

**Đối chiếu.** Bài `b11-exam`, 37 giây, đáp án `5`, điểm câu 0,5. Mã nộp `00000000-0000-4000-8000-000000000011`, mã lịch sử `453fb595-35da-590a-a0b3-d8688886b3c8`. Kiểm `GET /api/exams/grading-status` theo `attempt_id` và nộp lại cùng nội dung. Ba lần đọc `GET /api/history/{history_id}` cho cùng SHA-256 `93d09c5bcfdb003aaa0ae278bc559a3784d5f62079cb5ef970c385aebedf26bd` với `json.dumps(data, sort_keys=True, separators=(",", ":"))` mã hóa UTF-8.

Trước và sau phục hồi, kể cả hai lần nộp lại, đều có 1 lượt, 1 đáp án, 1 câu, 1 nhãn, 2 dòng tiến độ, 1 dòng tuần và 0 lỗi. Mã băm dưới đây được so trước khi mở lại.

| Tệp | SHA-256 của bản sao và của tệp vừa phục hồi, trước khi mở lại |
| --- | --- |
| `history/history.db` | `46d262ae6277c4fd775b4c2698c2368188f6ce50444d396c7d9534352c18f788` |
| `learner/learner.db` | `6e0d8243c23b20aa84793e9e78954030b800ac468b0e24546e78d0c090ff5cbf` |
| `item_bank.jsonl` | `a40672911338e1f6c03067a36460d27d10319229b2c7c07458385dc5562422d9` |

## Cảnh báo từ các phép thử riêng

- Trong `test_committed_wal_rows_and_bank_survive_restore`, đọc riêng tệp chính cho 0 hàng. Backup API giữ được hàng 42 ở cả hai DB. Dừng **mọi** tiến trình ghi trước sao lưu. Kho mẫu B11 cũ có 264 câu, 245 đủ điều kiện và 406 liên kết. Đổi nhãn giữ nguyên ba bảng tiến độ.
- Compose `up --wait` mất 5,788 giây. Thiếu thư mục gắn thì không tạo được container, gắn chỉ đọc thì kiểm sức khỏe lỗi. Mạng Docker nội bộ không công bố được cổng trong lần thử. Đã dùng mạng cầu, chỉ mở cổng cục bộ.
- `docker compose stop backend` đợi bài giả 12 giây và dừng sau 12,435 giây. Sau khi mở, trạng thái RAM đã trống, đọc theo mã lượt vẫn được 10/10. Hạn 310 giây không bảo đảm lưu xong. Kiểm mã thoát và lịch sử.
- `import api.router` cần `DATALAB_API_KEY` và `CLERK_JWKS_URL`, vẫn chạy khi thiếu riêng `TAVILY_API_KEY` hoặc `OPENROUTER_API_KEY`. Thiếu cấu hình TTS, `POST /api/voice/tts` trả 503.
- Checkout với `umask 077` từng khiến UID thường không đọc được `scripts.healthcheck`. Dùng `umask 022` riêng khi lấy mã. Next.js từng hết hạn ở địa chỉ số, dùng `localhost`. Khi cổng vừa mở, dùng `curl --retry-all-errors`.
- Chưa thử Clerk, OpenRouter, VNPT, Datalab, Tavily thật, HTTPS qua Caddy, máy triển khai, mất điện hay lược đồ khác. Không chạy workflow, OCR, nhập đề hoặc triển khai. Cần thử lại trên SHA chốt. Kết quả vận hành không thay thế thẩm định Toán.
