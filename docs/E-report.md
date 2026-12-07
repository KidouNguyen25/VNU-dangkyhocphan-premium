# Báo cáo Phase 2

## E. Rút ngắn giao dịch đăng ký (`POST /enrollments`)

### Điểm nghẽn

Sau khi bật cache đọc 1 giây (`load/results/2026-11-29-C/`), thời gian xử lý GET phía server giảm còn khoảng 6 ms, nhưng tải dồn sang đường ghi `POST /enrollments`: trung bình 5,8–6,6 trong khoảng 10 phiên DB đang chạy là phiên chờ khóa (khoảng 65%), và pool 20 kết nối luôn sát mức đầy.

Trong mỗi giao dịch đăng ký, ứng dụng giữ khóa hàng trên bảng `section` qua thêm hai câu truy vấn không cần nằm trong đoạn giữ khóa lớp: đọc danh sách lớp sinh viên đã đăng ký (`registered`) và gọi `lockKey` (`SELECT ... FOR UPDATE`) đọc lại dòng `idempotency_record` vừa cập nhật.

### Thay đổi

Commit `41ea74a` (PR #10, merge tại `764f56b`):

- `EnrollmentService.enroll`: chuyển `enrollmentRepository.registered(studentId, period.term())` lên trước `sectionRepository.lockSections(sorted)`. Đầu giao dịch đã giữ khóa tài khoản (`lockAccount`), nên danh sách lớp đã đăng ký của sinh viên không thể thay đổi song song; lần kiểm `currentPeriod()` thứ hai sau khi khóa lớp vẫn giữ nguyên.
- `IdempotencyRepository.completeKey` và `IdempotencyRepositoryImpl`: thêm `RETURNING response_body` vào câu `UPDATE idempotency_record`, decode và trả trực tiếp body dạng `jsonb`.
- `IdempotencyService.execute`: dùng trực tiếp body trả về từ `completeKey`, bỏ lần gọi `lockKey` thứ hai.

### Cấu hình đo

Preset `E` của notebook (`full_scenario.js`), một phiên Kaggle ngày 2026-12-07 (14:07–15:07 UTC). `E-off` chạy commit `1803450` (trước PR #10) và `E-on` chạy commit `764f56b` (sau PR #10); cả hai đều đặt `READ_CACHE_TTL_MS=1000`. Mức 1000 và 3000 VU, mỗi mức 3 lần, hai biến thể xen kẽ; warm-up 50 VU trong 20 giây. Seed 3000 sinh viên, 36 lớp, 2332 chỗ; 12 login/s, cửa sổ login 84 giây ở 1000 VU và 250 giây ở 3000 VU; giai đoạn rush được đo khoảng 92 giây.

Máy Kaggle có 4 vCPU và 31,3 GB RAM; OpenJDK 21.0.12.1, PostgreSQL 16.15, k6 0.54.0. Số liệu dưới đây là median (min–max) của ba lần chạy. Dữ liệu đầy đủ nằm trong `load/results/2026-12-07-E/`.

### Kết quả ở 1000 VU

| Biến thể | req/s | Rush p95 (ms) | Rush p99 (ms) | Enroll-201/s | Tỷ lệ 201 | Tới 201 p95 (ms) | CPU PostgreSQL | 5xx | Invariants |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| E-off | 941,9 (940,3–956,7) | 1320 (1284–1344) | 2039 (2024–2145) | 229,2 (228,1–232,5) | 99,5% (99,4–99,6) | 1636 (1594–1712) | 107% (103–107) | 0 | PASS |
| E-on | 936,1 (923,8–1007,2) | 1211 (1139–1297) | 1855 (1846–2011) | 227,6 (224,7–245,0) | 99,6% (99,6–99,7) | 1494 (1465–1602) | 118% (104–120) | 0 | PASS |

Chỉ `p99` (-9,0%, giảm 183 ms so với sai lệch 164,5 ms) vượt sai lệch; dải `E-on` (1846–2011 ms) nằm hẳn dưới `E-off` (2024–2145 ms). Các chỉ số còn lại (`req/s`, `Enroll-201/s`, `p95`, `Tới 201 p95`) đều trong sai lệch. Không lượt nào có 5xx hay `replay_mismatch`.

### Kết quả ở 3000 VU

| Biến thể | req/s | Rush p95 (ms) | Rush p99 (ms) | Enroll-201/s | Tỷ lệ 201 | Tới 201 p95 (ms) | CPU PostgreSQL | 5xx | Invariants |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| E-off | 1027,3 (1006,1–1153,3) | 3970 (3388–4296) | 5702 (5097–5896) | 212,1 (209,5–241,4) | 81,6% (80,6–82,0) | 4050 (3540–4334) | 122% (119–137) | 0 | PASS |
| E-on | 1167,9 (1142,2–1184,4) | 3414 (3372–3581) | 5074 (4767–5504) | 246,0 (243,4–248,1) | 83,6% (81,2–83,9) | 3602 (3471–3760) | 119% (115–120) | 0 (0–1) | PASS |

`Enroll-201/s` (+16,0%, tăng 33,9 so với sai lệch 31,9) vượt sai lệch, và dải của `E-on` (243,4–248,1) nằm hẳn trên `E-off` (209,5–241,4). `req/s` tăng 13,7%, rush p95 giảm 14,0%, tới 201 p95 giảm 11,1%; cả ba đều cùng chiều cải thiện nhưng trong sai lệch do một lượt `E-off` (`r1`) có biến động rộng hơn hai lượt còn lại. Lượt `run-E-on-3000-r1` ghi nhận 1 lỗi `5xx` (`databaseFailure=CannotCreateTransactionException`) trên tổng 321.122 request của ba lượt `E-on` (median 0, trong sai lệch). Không có `replay_mismatch`.

### E tác động thế nào

Số liệu trong bảng dưới là median của ba lần chạy (đơn vị thời gian là ms).

| VU | Biến thể | Enroll apiMs | Enroll dbMs | Write p95 phía k6 (ms) | Phiên DB chạy | Chờ khóa TB | CPU Java (%) | CPU PostgreSQL (%) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1000 | E-off | 318,3 | 25,6 | 1646 | 9,4 | 6,2 | 162,3 | 107,4 |
| 1000 | E-on | 324,7 | 26,0 | 1494 | 9,7 | 5,6 | 157,3 | 117,8 |
| 3000 | E-off | 366,9 | 27,8 | 4920 | 9,8 | 6,6 | 165,2 | 121,5 |
| 3000 | E-on | 317,2 | 22,2 | 4226 | 9,5 | 5,8 | 171,7 | 118,7 |

- Ở 3000 VU, `enroll dbMs` giảm 20,2% (27,8 còn 22,2 ms), `enroll apiMs` giảm 13,5% (366,9 còn 317,2 ms) và số phiên chờ khóa trung bình giảm 11,2% (6,6 còn 5,8). Giữ khóa lớp ngắn hơn giúp giải phóng kết nối nhanh hơn và đẩy `Enroll-201/s` tăng 16,0%.
- Ở 1000 VU, chờ khóa trung bình giảm từ 6,2 còn 5,6 phiên, nhưng `enroll apiMs` và `enroll dbMs` gần như đi ngang (318,3 so với 324,7 ms; 25,6 so với 26,0 ms), nên thông lượng chưa đổi. Lợi ích chỉ rõ khi tranh chấp khóa tăng mạnh ở 3000 VU.
- Số kết nối DB đỉnh vẫn chạm 21 ở mọi lượt (20 kết nối pool cộng 1 kết nối lấy mẫu) và CPU toàn máy ở 3000 VU đạt 91–92%. `enroll dbMs` chỉ chiếm khoảng 7–8% `enroll apiMs`, nên phần lớn thời gian còn lại vẫn nằm ở chờ kết nối từ pool và chờ CPU.

### Đánh đổi

- Độ đúng dữ liệu và idempotency không đổi: invariants PASS và `replay_mismatch` bằng 0 ở mọi lượt. `completeKey` trả thẳng cột `response_body` qua `RETURNING`, nên nội dung phản hồi lần đầu giống hệt khi replay.
- Đọc `registered(...)` trước `lockSections(...)` phụ thuộc vào bất biến khóa tài khoản (`lockAccount`) chạy đầu giao dịch; bất kỳ luồng ghi mới nào sửa `enrollment` của sinh viên sau này đều phải giữ nguyên quy ước khóa tài khoản trước.
- Một lượt `E-on` ở 3000 VU ghi nhận 1 lỗi `CannotCreateTransactionException` (503 khi chờ lấy kết nối quá 5 giây) trên 321.122 request, cho thấy pool 20 vẫn sát ngưỡng bão hòa khi tải ghi tăng.

### Quyết định

Tiêu chí giữ thay đổi: `req/s`, `enroll-201/s` hoặc p95 tốt hơn vượt sai lệch ở ít nhất một mức tải, và không chỉ số nào kém hơn vượt sai lệch.

- Ở 3000 VU, `Enroll-201/s` tăng 16,0%, vượt sai lệch.
- Ở 1000 VU, `p99` giảm 9,0%, vượt sai lệch.
- Ở cả hai mức, không chỉ số nào kém hơn vượt sai lệch.

**Đề xuất giữ E (đã merge ở PR #10).** Thay đổi nhỏ, không thêm cấu hình vận hành và cải thiện rõ thông lượng đăng ký thành công ở mức tải cao (3000 VU). Lượt đo cuối cần theo dõi thêm `CannotCreateTransactionException` từ mức 3000 VU trở lên.

### Giới hạn phép đo

Một phiên Kaggle; backend, PostgreSQL và k6 chạy chung máy (k6 dùng 54–65% một nhân). Chỉ 3 lần mỗi mức và chỉ ở 1000 và 3000 VU, trong cấu hình bật `READ_CACHE_TTL_MS=1000`. Máy phát tải "ổn" ở mọi lượt. Đây chưa phải final sweep Phase 2.
