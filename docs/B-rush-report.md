# Báo cáo Phase 2

## B. Admission control — đo rush

### Mục tiêu và cấu hình

Đo tác động của admission control lên tải rush, so sánh B-off với ba cấu hình giới hạn. Mỗi cấu hình chạy 3 lần ở 3000 và 10000 VU, trong cùng một phiên Kaggle và trên cùng commit `749250759218d1800f7c1b84c5dd49a142c51a0b` (`feat/phase-2-overload`). Notebook dùng `full_scenario.js`, seed 10000 sinh viên, 36 lớp, 2332 chỗ; warm-up 50 VU trong 20 giây. Tốc độ login đặt ở 12 login/s, tương ứng cửa sổ login 250 giây tại 3000 VU và 834 giây tại 10000 VU.

Máy Kaggle có 4 vCPU và 31,3 GB RAM; backend chạy OpenJDK 21, PostgreSQL 16.15, k6 0.54.0. Các con số dưới đây là median (min–max) của ba lần chạy. Bảng dữ liệu đầy đủ nằm trong `load/results/2026-11-25-B-rush/`.

### Kết quả ở 3000 VU

| Cấu hình | req/s | Rush p95 (ms) | Enroll-201/s | Thời gian tới 201 p95 (ms) | Bị từ chối | 5xx | Invariants |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| B-off | 875,7 (848,7–885,1) | 5103 (4596–5286) | 189,1 (178,5–191,5) | 5242 (4606–5315) | 0% | 0 | PASS |
| B-2-16-32 | 2025,3 (1972,2–2046,5) | 887,9 (879,8–963,3) | 80,6 (77,3–82,2) | 9063 (9022–9227) | 56,3% (56,0–57,7) | 0 | PASS |
| B-3-24-32 | 1934,6 (1824,2–2027,8) | 986,5 (776,3–1377,7) | 109,6 (108,6–111,7) | 8674 (8569–9472) | 55,6% (55,4–56,3) | 0 | PASS |
| B-4-32-64 | 1972,0 (1771,2–1975,9) | 928,5 (886,9–1405,6) | 104,3 (94,2–110,7) | 8815 (8767–9633) | 55,8% (54,7–56,8) | 0 | PASS |

### Kết quả ở 10000 VU

| Cấu hình | req/s | Rush p95 (ms) | Rush p99 (ms) | Enroll-201/s | Thời gian tới 201 p95 (ms) | Lỗi | Bị từ chối | Không phản hồi | Invariants |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| B-off | 992,7 (923,4–1124,0) | 16780 (12281–17404) | 19547 (15148–20300) | 92,9 (80,0–105,3) | 21118 (19689–24011) | 3,2% (3,0–4,0) | 0% | 3442 (2857–3565) | PASS |
| B-2-16-32 | 2192,2 (1866,8–2415,4) | 3778,8 (3257,4–4892,3) | 4648 (4105–5962) | 54,5 (53,4–54,8) | 21520 (19665–21555) | 1,5% (1,2–1,7) | 58,7% (56,9–59,1) | 3085 (2597–3691) | PASS |
| B-3-24-32 | 2080,8 (1989,4–2100,2) | 3890,8 (3699,9–4018,6) | 5822 (5130–6176) | 72,3 (71,9–77,0) | 21723 (20970–23298) | 1,3% (1,0–1,5) | 57,5% (55,8–58,3) | 2774 (2023–2838) | PASS |
| B-4-32-64 | 1929,2 (1898,3–2089,1) | 3951,9 (3852,8–3979,3) | 4846 (4328–5200) | 67,8 (64,9–70,0) | 23162 (22631–25456) | 1,7% (1,4–1,9) | 56,5% (55,7–56,8) | 3556 (2644–3632) | PASS |

### Nhận xét và quyết định

Admission control giảm rõ độ trễ rush. Ở 3000 VU, rush p95 giảm từ 5,10 giây xuống khoảng 0,89–0,99 giây; ở 10000 VU, giảm từ 16,78 giây xuống khoảng 3,78–3,95 giây. CPU PostgreSQL cũng thấp hơn khi bật B.

Tuy nhiên, `req/s` tổng tăng một phần vì request 429 được trả lời nhanh; nó không phản ánh số lượt đăng ký thành công. `enroll-201/s` giảm ở cả hai mức tải với mọi cấu hình B: giảm khoảng 42–57% tại 3000 VU và 22–41% tại 10000 VU so với B-off. Thời gian tới 201 p95 tăng tại 3000 VU và không cải thiện tại 10000 VU. B từ chối khoảng 56–59% request, nhưng vẫn có 2774–3556 request không phản hồi ở 10000 VU; tỷ lệ lỗi cũng còn 1,3–1,7%.

Theo tiêu chí giữ B trong kế hoạch (enroll-201/s không thấp hơn, đồng thời p95 enrollment và rush tốt hơn), không cấu hình nào đạt. **Đề xuất không giữ các mức B đã thử và để các toggle admission ở 0 trong Docker Compose.** Nếu nhóm muốn tiếp tục B, cần thử mức giới hạn khác rồi đo lại; không kết luận thắng dựa riêng vào req/s hoặc rush p95.

Trong các lượt B-off ở 10000 VU, log ghi nhận một `internalFailure=CannotCreateTransactionException`; các biến thể B-on không ghi nhận 5xx. Cần đối chiếu lỗi này với kết quả Stage 1 và xác nhận gate D với Person 2 trước khi quyết định làm phần ánh xạ 503.

### Giới hạn phép đo

Kết quả đại diện cho một phiên Kaggle, với backend, PostgreSQL và k6 chạy trên cùng máy. Invariants PASS ở mọi lượt. Phép đo này chỉ là B-rush; chưa thay thế phép đo B-login và B-overlap của Person 1, cũng chưa phải final sweep Phase 2.
