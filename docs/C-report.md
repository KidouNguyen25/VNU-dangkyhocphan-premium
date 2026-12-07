# Báo cáo Phase 2

## C. Bộ nhớ đệm đọc 1 giây cho `GET /sections` và `GET /registration`

### Điểm nghẽn

Ở Stage 1 (`load/results/2026-11-24-stage1/`), tại 1000 và 3000 VU mỗi request GET mất 133–142 ms phía server, và gần hết thời gian đó là DB (`dbMs` 132–141 ms). Mọi VU gửi cùng một truy vấn `/sections?hasSeats=true`, nên DB lặp lại một việc giống nhau hàng trăm lần mỗi giây và tranh 20 kết nối của pool với các request đăng ký.

### Thay đổi

Commit `fb6ec8f` (PR #3) thêm `TtlCache` trong `domain/`:

- `SectionService.sections` lưu các dòng lớp theo từng `SectionQuery`.
- `RegistrationPeriodService.registration` lưu đợt đăng ký hiện tại; `serverTime` luôn là giờ thật.
- TTL lấy từ `READ_CACHE_TTL_MS` (mặc định trên `main` là 0, tức tắt). Quá 1000 key thì xóa cả bảng.
- Đăng nhập, đăng ký, hủy và các lệnh ghi của admin vẫn đọc thẳng repository, nên không quyết định nào dùng dữ liệu cũ.

### Cấu hình đo

Preset `C` của notebook (`full_scenario.js`), một phiên Kaggle ngày 2026-11-29 (09:08–10:09 UTC). Cả hai biến thể chạy cùng commit `a82e8a4` (`main`); `C-off` dùng env rỗng, `C-on` đặt `READ_CACHE_TTL_MS=1000`. Mức 1000 và 3000 VU, mỗi mức 3 lần, hai biến thể xen kẽ; warm-up 50 VU trong 20 giây. Seed 3000 sinh viên, 36 lớp, 2332 chỗ; 12 login/s, cửa sổ login 84 giây ở 1000 VU và 250 giây ở 3000 VU; giai đoạn rush được đo khoảng 92 giây.

Máy Kaggle có 4 vCPU và 31,3 GB RAM; OpenJDK 21.0.12.1, PostgreSQL 16.15, k6 0.54.0. Số liệu dưới đây là median (min–max) của ba lần chạy. Dữ liệu đầy đủ nằm trong `load/results/2026-11-29-C/`.

### Kết quả ở 1000 VU

| Biến thể | req/s | Rush p95 (ms) | Rush p99 (ms) | Enroll-201/s | Tỷ lệ 201 | Tới 201 p95 (ms) | CPU PostgreSQL | 5xx | Invariants |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| C-off | 882,0 (848,2–892,6) | 1290 (1227–1304) | 1849 (1809–1873) | 214,8 (206,5–217,6) | 99,8% | 1418 (1381–1455) | 114% (114–118) | 0 | PASS |
| C-on | 939,9 (875,4–956,1) | 1285 (1237–1485) | 2091 (2045–2370) | 228,3 (212,9–232,5) | 99,6% | 1657 (1634–1887) | 104% (100–105) | 0 | PASS |

Notebook xếp mọi chỉ số ở mức này vào "trong sai lệch".

### Kết quả ở 3000 VU

| Biến thể | req/s | Rush p95 (ms) | Rush p99 (ms) | Enroll-201/s | Tỷ lệ 201 | Tới 201 p95 (ms) | CPU PostgreSQL | 5xx | Invariants |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| C-off | 922,8 (877,8–999,6) | 4787 (4185–4866) | 6022 (5908–6512) | 201,5 (186,8–214,1) | 84,6% (83,8–86,6) | 4884 (4264–5021) | 126% (115–136) | 0 | PASS |
| C-on | 1062,2 (1041,9–1076,9) | 4129 (3958–4673) | 5982 (5724–6293) | 222,0 (221,3–228,5) | 83,5% (81,9–83,6) | 4255 (3947–4777) | 117% (116–124) | 0 | PASS |

Chỉ req/s (+15,1%) vượt sai lệch giữa các lần. Enroll-201/s tăng 10,2% nhưng mức tăng (20,5) nhỏ hơn sai lệch (27,3); rush p95 giảm 13,7%, cũng trong sai lệch. Không lượt nào có 5xx hay `replay_mismatch`.

### Cache tác động thế nào

Số liệu trong bảng dưới là median của ba lần chạy (đơn vị thời gian là ms).

| VU | Biến thể | GET apiMs | GET dbMs | GET p95 phía k6 (ms) | Enroll apiMs | Enroll dbMs | Phiên DB chạy | Chờ khóa TB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1000 | C-off | 147,4 | 146,2 | 1146 | 208,5 | 26,9 | 9,1 | 5,8 |
| 1000 | C-on | 6,4 | 5,0 | 671 | 328,3 | 26,2 | 9,9 | 6,5 |
| 3000 | C-off | 161,5 | 159,5 | 4144 | 244,3 | 29,1 | 10,2 | 6,4 |
| 3000 | C-on | 6,1 | 4,4 | 3235 | 354,6 | 26,9 | 10,0 | 6,6 |

- Cache giảm đúng phần truy vấn đọc: thời gian xử lý GET phía server giảm khoảng 25 lần (147 ms còn 6 ms), CPU PostgreSQL giảm 7–9%.
- GET phía k6 vẫn chậm (p95 0,7–3,2 giây). `apiMs` chỉ đếm từ lúc filter nhận request, nên phần còn lại là thời gian chờ trước đó; máy đã dùng 86–91% CPU.
- Enroll chậm hơn 45–57% trong khi `enroll dbMs` không đổi (khoảng 27 ms). Phần tăng nằm ngoài các câu truy vấn được đo. Số kết nối DB đỉnh đạt 20–21 ở mọi lượt (pool 20 gần như luôn đầy), nên nhiều khả năng enroll chờ lấy kết nối. Đây là suy luận, chưa đo trực tiếp.
- Ở cả hai biến thể, trung bình 5,8–6,6 trong khoảng 10 phiên DB đang chạy là phiên chờ khóa (khoảng 65%), nhưng `enroll dbMs` chỉ chiếm 8–13% `enroll apiMs`.
- VU lặp nhanh hơn (số request tăng 7% ở 1000 VU, 15% ở 3000 VU), nên nhiều lượt đăng ký hơn cùng chen vào đường ghi. Khả năng đọc dư ra phần lớn biến thành hàng đợi ở đường ghi, không thành lượt đăng ký thành công.

### Đánh đổi

- Số chỗ và đợt đăng ký ở hai endpoint đọc có thể cũ tối đa 1 giây. Quyết định đăng ký và hủy không bị ảnh hưởng: invariants PASS và `replay_mismatch` bằng 0 ở mọi lượt.
- Danh sách "còn chỗ" cũ đưa thêm VU vào lớp đã đầy: số 409 tăng từ 35 lên 82 ở 1000 VU và từ 3330 lên 4158 ở 3000 VU; tỷ lệ 201 giảm 0,2 và 1,1 điểm.
- Bộ nhớ: tối đa 1000 key, mỗi key giữ tối đa 101 dòng.
- Mức trúng cache trong kịch bản này thuộc trường hợp thuận lợi nhất, vì mọi VU gửi cùng một truy vấn. Cache chỉ bỏ được câu truy vấn DB, không bỏ được việc dựng JSON và tính SHA-256 cho ETag.

### Quyết định

Tiêu chí giữ thay đổi: `req/s`, `enroll-201/s` hoặc p95 tốt hơn vượt sai lệch ở ít nhất một mức tải, và không chỉ số nào kém hơn vượt sai lệch.

- Ở 3000 VU, `req/s` tăng 15,1%, vượt sai lệch.
- Ở cả hai mức, không chỉ số nào kém hơn vượt sai lệch. Chỉ số xấu đi nhiều nhất là thời gian tới 201 p95 ở 1000 VU (+17%) và p99 (+13%); cả hai trong sai lệch theo quy tắc của notebook, dù dải số của hai biến thể không chồng nhau.
- `Enroll-201/s` tăng 6,3% ở 1000 VU và 10,2% ở 3000 VU, cả hai trong sai lệch. Ở 3000 VU, dải của `C-on` (221,3–228,5) đã nằm hẳn trên dải của `C-off` (186,8–214,1).

**Đề xuất giữ C và đặt mặc định `READ_CACHE_TTL_MS=1000`.** Bằng chứng còn yếu: lợi rõ duy nhất là `req/s`, và phần đọc giải phóng được phần lớn biến thành hàng đợi ở đường ghi. Lượt đo cuối cần theo dõi thời gian tới 201 ở 1000 VU. Khi bật mặc định, test tích hợp đặt `app.cache.ttl-ms=0` để không đọc phải dữ liệu cũ.

### Giới hạn phép đo

Một phiên Kaggle; backend, PostgreSQL và k6 chạy chung máy (k6 dùng 51–60% một nhân). Chỉ 3 lần mỗi mức và chỉ ở 1000 và 3000 VU. Máy phát tải ổn ở mọi lượt..
