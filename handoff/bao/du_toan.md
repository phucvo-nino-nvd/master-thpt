# Chi phí vận hành một tháng

**VI** · Với 10.000 học sinh hoạt động, 8% dùng Pro và 5.000 lượt tìm đề, nhóm ước tính chi phí vận hành 21.913.942 đ/tháng, tức 2.191 đ/người. Đây là kịch bản cơ sở, chưa tính phí thu tiền, thuế, tiếp thị và duyệt câu.

**EN** · With 10,000 monthly active learners, 8% on Pro and 5,000 document searches, we estimate monthly operating costs of VND 21,913,942, or VND 2,191 per learner. This base case excludes payment processing, taxes, marketing and human review.

Đơn vị tiền là đồng/tháng. Hai cột bình quân lấy chi vận hành chia cho số học sinh hoặc số Pro. **Phí thẻ Mỹ tính riêng**, chỉ minh họa khi bên bán có tài khoản Stripe Mỹ và khách dùng thẻ Mỹ.

| Học sinh | Mức | Pro | Phút STT | Ký tự TTS | Lượt mô hình | Vận hành | Mỗi người | Mỗi Pro | Phí thẻ Mỹ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | Ít | 8 | 31,5 | 20.000 | 7.148 | 2.774.011 | 27.740 | 346.751 | 99.655 |
| 100 | Cơ sở | 8 | 103 | 80.000 | 26.104 | 2.830.868 | 28.309 | 353.858 | 99.655 |
| 100 | Nhiều | 8 | 206 | 160.000 | 69.485 | 2.969.323 | 29.693 | 371.165 | 99.655 |
| 100 | Kho trống | 8 | 103 | 80.000 | 31.757 | 4.405.285 | 44.053 | 550.661 | 99.655 |
| 1.000 | Ít | 80 | 315 | 200.000 | 71.466 | 2.960.075 | 2.960 | 37.001 | 996.553 |
| 1.000 | Cơ sở | 80 | 1.030 | 800.000 | 261.049 | 3.738.240 | 3.738 | 46.728 | 996.553 |
| 1.000 | Nhiều | 80 | 2.060 | 1.600.000 | 694.855 | 6.196.751 | 6.197 | 77.459 | 996.553 |
| 1.000 | Kho trống | 80 | 1.030 | 800.000 | 317.579 | 21.524.456 | 21.524 | 269.056 | 996.553 |
| 10.000 | Ít | 800 | 3.150 | 2.000.000 | 714.667 | 7.787.311 | 779 | 9.734 | 9.965.533 |
| 10.000 | Cơ sở | 800 | 10.300 | 8.000.000 | 2.610.482 | 21.913.942 | 2.191 | 27.392 | 9.965.533 |
| 10.000 | Nhiều | 800 | 20.600 | 16.000.000 | 6.948.540 | 52.039.070 | 5.204 | 65.049 | 9.965.533 |
| 10.000 | Kho trống | 800 | 10.300 | 8.000.000 | 3.175.782 | 199.776.102 | 19.978 | 249.720 | 9.965.533 |

## Cách tính và rủi ro

- [Bảng chi tiết](du_toan.csv) tách từng khoản. Mức cơ sở 10.000 người gồm hạ tầng 442.510 đ, nhận dạng giọng nói 8.400.000 đ, đọc thành tiếng 3.040.000 đ, mô hình 7.337.244 đ, nạp tiền và tìm/đọc đề 2.694.188 đ.
- Mức cơ sở chọn đều 3 đề và 24 câu luyện/người. Trong [kho của nhánh này](mau_chi_phi.json), `answer_of` không lấy được khóa của 82/132 câu thi (6 đề 22 câu) và 129/260 câu luyện có nhãn. Giả sử không bỏ trống, sai 50% câu thiếu khóa, 30% câu ngắn có khóa số và 20% câu có khóa còn lại.
- [Chấm nền](../../backend/main.py) bỏ qua câu khớp khóa. Nếu cả khóa và đáp án đều là số, trả lời sai chỉ gọi Jev. Câu sai khác và mọi câu thiếu khóa gọi GPT, nếu sai thì gọi Jev. Flash kiểm 76/82 và 123/129 câu thiếu khóa, cơ sở 3 lượt/câu cần kiểm. Mỗi lời kể gọi Jev một lần, 10% thêm một lần sau kiểm phép tính. Gợi ý, giải, chat, soạn mỗi nhóm gọi GPT một lần. Gắn nhãn tối đa 8 câu/lượt. Chưa tính thử lại.
- **Kho trống** giả định vẫn có bài đang làm, hết câu dự phòng mỗi lần [bổ sung](../../backend/main.py). Mỗi đề đều có lỗi. Mỗi đề và mỗi câu luyện kích hoạt một lượt tìm. Ở 10.000 người, 10% trong 270.000 lượt tìm mang về 27.000 tệp mới, mỗi tệp 8 trang và 22 câu. Mỗi lượt còn lại soạn 6 câu, tổng 1.458.000 câu soạn. Đây là kịch bản cực đoan.
- **Đề xuất giới hạn** 5.000 lượt tìm/tháng cho 10.000 người, hoãn cả đọc và soạn bù khi hết ngân sách. Khi kho trống, phí tìm giảm từ 112.241.360 xuống 1.874.160 đ, tổng vận hành từ 199.776.102 xuống 22.555.910 đ. Sản phẩm chưa áp giới hạn này.
- Cơ sở giả định 50% Free thử một lần, mỗi Pro ghi 20 đoạn × 30 giây, gửi đọc 10.000 ký tự và hỏi 20 tin. Tính tròn mỗi đoạn lên một phút sẽ tăng 6.300.000 đ ở 10.000 người. Nếu 100% Free thử, mỗi Pro ghi 40 đoạn và hỏi 40 tin, giữ nguyên mục khác thì vận hành tốn 28.316.124 đ. Chưa đo mùa thi thực tế.
- Khi tăng từng giả định riêng từ cơ sở lên nhiều, yếu tố ảnh hưởng nhất là đề thi chấm nền/người ở 100 người (+33.742 đ), lượt tìm tài liệu/100 người ở 1.000 người (+624.720 đ), bản ghi/Pro ở 10.000 người (+6.321.494 đ).
- Với 10.000 người ở mức cơ sở, tiền duyệt là 11.600 × `REVIEW_VND_PER_QUESTION`. Nếu thay mô hình và giữ số lượt, tiền gọi V là 2.610.482 × `V_VND_PER_CALL`. Chưa có hai đơn giá này.

## Giá tham chiếu và tái lập

Tra ngày 02/01/2027, [Wise 01/01/2027](https://wise.com/vn/currency-converter/usd-to-vnd-rate/history/01-01-2027) 26.030 đ/USD. Làm tròn từng khoản đến đồng.

- [Lightsail](https://aws.amazon.com/lightsail/pricing/) Linux IPv4 2 GB 12 USD, [Workers](https://developers.cloudflare.com/workers/platform/pricing/) và [Pages](https://developers.cloudflare.com/pages/functions/pricing/) chung gói 5 USD, [Clerk](https://clerk.com/pricing) miễn tới 50.000 MRU. Chưa kiểm sức tải máy. Ví dụ [Billing](https://clerk.com/billing) thu 0,7% + 2,9% + 0,3 USD mỗi giao dịch 4,96 USD theo giá đề xuất 129.000 đ. [Stripe](https://stripe.com/global?locale=en-US) chưa liệt kê Việt Nam cho bên bán mở tài khoản trực tiếp.
- Mua tròn gói tháng [STT](https://vnptai.io/smartvoice/vi/service-packages?service=speech-to-text) 2.100.000 đ/3.000 phút, [TTS](https://vnptai.io/smartvoice/vi/service-packages?service=text-to-speech) 190.000 đ/500.000 ký tự. [Tavily](https://docs.tavily.com/documentation/api-credits) nâng cao 2 tín dụng/lượt, miễn 1.000 rồi 0,008 USD/tín dụng. [Datalab](https://www.datalab.to/pricing) Balanced 4 USD/1.000 trang.
- [OpenRouter](https://openrouter.ai/api/v1/models) và [Jev](https://openrouter.ai/typesafe/jev-1.13) tính USD/triệu token vào/ra, gpt-oss-120b 0,09/0,36, jev-1.13 0,042/0, deepseek-v4.1-flash 0,05/0,24, deepseek-v3.2 0,26/0,38. [Nạp tiền](https://openrouter.ai/docs/faq) 5,5%, tối thiểu 0,8 USD/lần. Đếm đầu vào giả lập bằng `o200k_base`, cộng 15% cho định dạng, lịch sử và công cụ. Token ra là giả định.
- Vòng 1 dùng 2.783 Pro, 32.014 Free, cả [SmartBot](https://vnptai.io/smartbot/vi/price) và [SmartReader](https://vnptai.io/smartreader/vi/price). Bốn dịch vụ VNPT tốn 125.040.000 đ, bằng 56,3% doanh thu gói 399.000 đ/5 tháng quy theo tháng. Mục tiêu 8% tính trên người hoàn thành bài đầu vào. Bảng này dùng người hoạt động tháng, OpenRouter và Datalab.

Từ gốc kho chạy `python handoff/bao/du_toan.py --check` để so bảng, bỏ `--check` để tạo lại. Xem [giả định và đơn giá](du_toan.py). Dùng Python backend chạy `python handoff/bao/do_prompt.py --check` để so mẫu, thay bằng `--write` để đo lại. Lần đầu có thể cần tải bộ từ công khai.
