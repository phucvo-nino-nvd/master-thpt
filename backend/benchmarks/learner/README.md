# B6 · Đối chứng chẩn đoán ngoại tuyến

**Khi đã bật Verifier, thêm lời kể giúp sửa 13 ca và làm sai 3 ca trong 120 ca thử.**
Khi đã có lời kể, bật Verifier giúp sửa 2 ca. Khoảng ước lượng của mức tăng thứ hai còn chứa 0.
Đây là phép thử cơ chế trên dữ liệu viết sẵn, dùng bộ phân loại thay thế. Chưa đo mô hình trực tuyến,
nhận dạng giọng nói, chất lượng gợi ý hay tiến bộ của học sinh.

## Kết quả trên 24 đề kiểm tra

Mỗi đề có 5 cách giải thích cho cùng một đáp số sai. Cả bốn nhánh đều nhận đề, đáp số sai và bước làm.
Lời kể là văn bản thêm vào sau bước làm. [Kết quả máy đọc được](test-summary.json) lưu cả mã ca đổi kết quả.

| Lời kể | Verifier | Đúng / 120 | Đúng khi đủ căn cứ / 72 | F1 vĩ mô | Qua ngưỡng 0,65 / 72 | Sai trong nhóm ≥ 0,80 |
|---|---|---:|---:|---:|---:|---:|
| Không | Tắt | 81 | 33 | 0,586 | 12 | 5/12 |
| Không | Bật | 87 | 39 | 0,634 | 20 | 5/20 |
| Có | Tắt | 95 | 47 | 0,734 | 20 | 0/20 |
| Có | Bật | 97 | 49 | 0,752 | 25 | 0/25 |

**Chất lượng đầu ra (VNPT 1.2).** Với cả hai nguồn hỗ trợ, bộ thay thế nhận đúng 23/24 lỗi tính toán,
13/24 lỗi khái niệm và 13/24 lỗi đọc đề. Cả bốn nhánh đều nhận ra 48/48 ca thiếu căn cứ.
Cả 48 lời kể này trùng mẫu chữ trong tập phát triển. Chỉ số 97/120 vì thế dễ gây lạc quan quá mức.

**Kiểm soát rủi ro (VNPT 1.3).** Không nhánh nào chốt lỗi cụ thể trên 48 ca thiếu căn cứ.
Nhánh đủ chỉ có 25/72 ca có căn cứ qua ngưỡng tin cậy của loại lỗi, còn 47 ca cần hỏi thêm.
Hai ngưỡng 0,65 và 0,80 tình cờ chọn cùng nhóm với thang điểm này. Gói A thiếu mã kiến thức đã xác nhận,
nên chưa thể suy ra quyết định của giao diện hay độ đúng của việc giao bài.

| Chỉ đổi một yếu tố | Sai → đúng | Đúng → sai | Chênh lệch điểm phần trăm | Khoảng bootstrap 95% |
|---|---:|---:|---:|---:|
| Thêm lời kể khi tắt Verifier | 17 | 3 | +11,67 | 5,00–18,33 |
| Thêm lời kể khi bật Verifier | 13 | 3 | +8,33 | 2,50–14,17 |
| Bật Verifier khi thiếu lời kể | 6 | 0 | +5,00 | 1,67–9,17 |
| Bật Verifier khi có lời kể | 2 | 0 | +1,67 | 0,00–4,17 |

Ghép cặp theo ca, lấy mẫu có hoàn lại theo **đề** 5.000 lần với hạt 59. Khoảng mô tả độ nhạy theo bộ đề.
Trong mỗi nhánh bật Verifier, 61/120 ca yêu cầu kiểm tra, 57 ca có kết quả SymPy, 9 ca có mâu thuẫn số học.

- Ở T35/`5056553C3`, bước `11 − 2 = 10` chuyển từ đọc đề sang tính toán sau kiểm tra.
- Ở T41/`5AD3D7052`, lời kể về việc đọc nhầm cos khiến bộ phân loại đổi nhầm sang tính toán.
  Hai ca bị làm sai còn lại là T17/`928C95FAB` và T59/`1AC9F915B`. Cả ba đều dưới ngưỡng 0,65.
  Nếu bỏ riêng ca T59 mà gói A đánh dấu còn tranh luận, thêm lời kể khi bật Verifier giúp 13, hại 2 trên 119 ca.

## Cách đo và chạy lại

Gói A tại mốc `a31ed333` cung cấp 360 ca, chia sẵn `dev`, `val`, `test`, mỗi tập 24 đề.
Chỉ dùng nhãn `dev` để huấn luyện. Dùng `val` để kiểm tra đường chạy và phát hiện lỗi tách biểu thức
như `3²·5/3 = 15`. Đo `test` một lần sau sửa, sau đó phát lại để xác minh. Giữ nguyên bộ phân loại và nhãn.
Giải nén gói A ngoài kho. Từ thư mục `backend` với môi trường đã có các gói của dự án, chạy PowerShell
như sau (đã kiểm tra trên Python 3.13.1 và SymPy 1.14.0).

```powershell
$pkg = Read-Host 'Đường dẫn thư mục MASTER_THPT_EDU_A đã giải nén'
$cases = Join-Path $pkg 'Regression_Tests\data\cases.json'
python -B -X utf8 -m benchmarks.learner.run --cases $cases --split test
python -B -X utf8 -m pytest -q -p no:cacheprovider tests/units/unit_test_learner_benchmark.py
```

Thêm `--out` với đường dẫn JSON mới để lưu dự đoán từng ca. So `sha256` của dữ liệu, các mục `metrics`
và `pairs` với JSON gốc. Lần phát lại khớp toàn bộ 480 dự đoán, điểm tin cậy, cờ kiểm tra và số tổng hợp.
Chỉ `product_functions_sha256` khác. Lúc đo, `main.py` thay đổi số dòng nên `inspect` bỏ sót dòng
`@traceable` của `diagnose_transcript`. Dấu gốc bắt đầu bằng `8c448719`. Khi tính cả dòng này, dấu bắt đầu
bằng `5ad41e4d`. Bỏ đúng dòng đó khỏi phần nguồn trích được khi phát lại cho dấu gốc.

CLI chặn kết nối mạng và SQLite, tắt tracing.
Không gọi API, OCR hay parser. [Mã chạy](run.py) dùng `build_diagnosis_prompt`, `diagnose_transcript`,
`classify` và `calculation_checks` của sản phẩm. Thay `TypeSafeClient` bằng 5 láng giềng gần nhất,
bỏ ID, đáp án chuẩn, lời giải, nhãn và lịch sử khỏi đầu vào suy luận. So cosine trên tập từ đơn và cặp từ,
chuẩn hóa số, cộng điểm bước làm, lời kể và 1/3 điểm đề kèm đáp số sai. Độ tin cậy ban đầu là tỷ lệ phiếu thắng.

Bộ thay thế yêu cầu Verifier khi thấy phép số học bằng chữ số. Chỉ khi kết quả trả về mâu thuẫn với
một đẳng thức số cụ thể, bộ thay thế mới ưu tiên lỗi tính toán. Điểm khi đó bằng tỷ lệ nhãn tính toán
trên các ca mâu thuẫn ở `dev` sau làm trơn cộng một. Quy tắc này có thể bỏ sót phép tính bằng chữ hoặc
nhầm lỗi phụ với nguyên nhân chính. Các điểm này chưa được hiệu chuẩn cho học sinh thật.

[Hàm score](scoring.py) dùng lại được với dự đoán đã thu hợp lệ. Truyền danh sách ca có `id`, `qid`, `cause`,
bảng `predictions[id][arm]` chứa `label`, `confidence` và ngưỡng. Cần đúng bốn nhánh trong `ARMS`.
Ba nhãn đối chiếu là `wrong_concept`, `calculation_error`, `misread_question`. Chỉ ghi `ask` khi mô hình
nói rõ thiếu căn cứ. Giữ riêng `other` và các mã ngoài ba lớp. Chưa kiểm chứng toàn bộ 11 loại lỗi.
