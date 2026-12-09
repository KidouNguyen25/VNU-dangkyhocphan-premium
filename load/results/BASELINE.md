# Mốc đo luồng đăng ký (pha 2)

Mốc dùng để so sánh mỗi khi sửa luồng `GET /sections`, `POST /enrollments`, `DELETE /enrollments/{id}`.
Số đo thô: [baseline_enroll_local_20261208.json](baseline_enroll_local_20261208.json) (`--summary-export` của k6).

## Điều kiện đo

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-08, commit `11bbb13` |
| Cách chạy | `run-local.ps1 -SkipBuild` (docker-compose.yml + docker-compose.local.yml, tắt rate limit) |
| Máy | Windows 11, Docker Desktop, API và PostgreSQL 16 cùng máy |
| DB_POOL_SIZE | 20 |
| Dữ liệu | seed_dev.sql: 1000 SV, 20 học phần, 36 lớp, đợt OPEN |
| Trạng thái trước đo | đã reset bằng `load/scripts/reset_enrollment.sql` (0 lượt đăng ký) |
| k6 | `load/k6/enroll_only.js`, grafana/k6 trong Docker, cùng network với api |
| Tải | 100 VU, ramp 15s, giữ 45s, ramp-down 15s (tổng 1m15s) |

## Kết quả

| Chỉ số | Giá trị |
|---|---|
| http_reqs | 9028 (119.2 req/s), trong đó 100 lần đăng nhập |
| Vòng lặp (xem lớp → đăng ký → hủy) | 2976 (39.3/s) |
| enroll_duration_ms | p50 12 ms · p95 33.25 ms · p99 67.75 ms · max 273 ms |
| sections_duration_ms | p50 3 ms · p95 6 ms · p99 17.25 ms |
| cancel_duration_ms | p50 9 ms · p95 29 ms · p99 113.5 ms |
| http_req_duration{flow:enroll} (cả 3 bước) | p50 7.03 ms · p95 26.8 ms · p99 66.25 ms |
| error_rate | 0.00% (0/8928) |
| enroll 201 / 409+422 | 2976 / 0 |
| Bất biến [a]–[g] sau tải | đều 0 dòng |

## Đọc số đo cho đúng

- req/s ở đây **không phải thông lượng tối đa**: mỗi vòng ngủ 2 s, nên 100 VU tự giới hạn ở khoảng
  100 × 3 / 2.03 ≈ 148 req/s ở pha giữ tải. Mốc này là độ trễ ở ~120 req/s. Muốn đo trần thì tăng VU.
- `enroll_duration_ms` đo bằng `Date.now()` (độ phân giải 1 ms, gồm cả chi phí phía k6).
- Mỗi vòng đều hủy ngay, lớp không bao giờ đầy, nên mốc này không có tranh chấp chỗ (0 lần 409/422).

## Quy tắc khi đo lại

1. Luôn reset trước khi đo: `load/scripts/reset_enrollment.sql` (run-local.ps1 tự làm ở bước 7).
2. Giữ nguyên điều kiện ở bảng trên (VU, ramp/hold, DB_POOL_SIZE, seed) hoặc ghi rõ cái đã đổi.
3. Chạy `docker/verify/invariants.sql` sau tải; mọi truy vấn phải trả 0 dòng.

## Sau bước 1–2 (503 khi hết kết nối, cache GET /sections và /registration), 2026-12-09

Cùng máy, cùng cách đo (enroll_only.js, ramp 15s, giữ 45s), DB_POOL_SIZE=20, reset trước mỗi lần. Mỗi lần đo đều khởi động lại API.

| Cấu hình | VU | req/s | enroll p50/p95/p99 (ms) | sections p95/p99 (ms) | hủy p95 (ms) | Lỗi | Bất biến |
|---|---|---|---|---|---|---|---|
| Mốc (trước bước 1–2) | 100 | 119.2 | 12 / 33.3 / 67.8 | 6 / 17.3 | 29 | 0 % | 7/7 |
| Cache 1 s | 100 | 118.6 | 11 / 25.0 / 166.2 | 5 / 8 | – | 0 % | 7/7 |
| Tắt cache | 100 | 117.8 | 13 / 40.4 / 183.8 | 10 / 44.4 | – | 0 % | 7/7 |
| Tắt cache, lần 1 | 500 | 597.6 | 11 / 29 / 58 | 11 / 59 | 26 | 0 % | 7/7 |
| Tắt cache, lần 2 | 500 | 593.2 | 9 / 27 / 51 | 9 / 69.5 | 26 | 0 % | 7/7 |
| Tắt cache, lần 3 | 500 | 595.1 | 11 / 27 / 48 | 9 / 27 | 24 | 0 % | 7/7 |
| Cache 1 s, lần 1 | 500 | 569.8 | 13 / **330** / 468 | 36 / 272 | **331** | 0 % | 7/7 |
| Cache 1 s, lần 2 | 500 | 580.1 | 11 / **261** / 373 | 6 / 143 | **259** | 0 % | 7/7 |
| Cache 1 s, lần 3 | 500 | 599.6 | 9 / 24 / 39 | 3 / 6 | 21 | 0 % | 7/7 |

Nhận xét:

- Cache làm `GET /sections` nhanh hơn khi chạy bình thường (p95 9–11 ms xuống 3–6 ms ở 500 VU), nhưng ở mức tải này `GET /sections` chưa phải điểm nghẽn.
- 2/3 lần bật cache ở 500 VU có p95 đăng ký và **hủy** tăng lên 250–330 ms. Hủy không đi qua cache, nên nhiều khả năng do môi trường (Docker Desktop trên laptop), nhưng chưa loại trừ được. Cần đo lặp lại trên Kaggle (notebook có `CACHE_TTL_MS`) trước khi kết luận về cache.
- Bước 1 kiểm bằng cách giữ khóa lớp 1 và đặt pool = 2: image cũ trả **500 `INTERNAL_ERROR`** sau 5 s cho request không lấy được kết nối; image mới trả **503 `SERVICE_UNAVAILABLE` + `Retry-After: 1`**, và `DB_CONNECTION_TIMEOUT_MS=1000` rút thời gian chờ còn 1 s.

## Kaggle: có và không có cache, 1000 VU, 2026-12-09

Notebook `loadtest_kaggle.ipynb`, commit `542c9be`, `enroll_only.js`, 1000 SV, `DB_POOL_SIZE=20`, `DB_CONNECTION_TIMEOUT_MS=5000`. Cả 6 lần đều trên máy 4 CPU, 31 GB RAM. Mỗi cấu hình chạy 3 lần, nhưng **không xen kẽ**: 3 lần tắt cache chạy trước (02:34–03:01 UTC), 3 lần bật cache chạy sau (03:13–03:42 UTC). Dữ liệu gốc nằm ở `load/results/kaggle/<cấu hình>_<lần>/`.

### Lượt chính (1000 VU, 120 s, có bước đăng nhập ở đầu)

| Cấu hình | req/s | luồng đăng ký p50 / p95 / p99 (ms) | `GET /sections` p50 / p95 (ms) | login p95 (s) | 409 | 5xx | Bất biến | QC |
|---|---|---|---|---|---|---|---|---|
| Tắt cache, lần 1 | 444.5 | 586 / 2920 / 7119 | 593 / 3710 | 11.7 | 12 | 0 | 7/7 | p99 trượt |
| Tắt cache, lần 2 | 402.1 | 718 / 3267 / 8947 | 717 / 4146 | 14.1 | 11 | 0 | 7/7 | p95, p99 trượt |
| Tắt cache, lần 3 | 323.5 | 1133 / 5247 / 9302 | 1162 / 6134 | 13.8 | 0 | 1 (503) | 7/7 | p95, p99 trượt |
| Cache 1 s, lần 1 | 489.6 | 402 / 2859 / 6784 | 256 / 3629 | 11.2 | 103 | 0 | 7/7 | p99 trượt |
| Cache 1 s, lần 2 | 398.9 | 498 / 3203 / 12072 | 361 / 5758 | 17.3 | 32 | 0 | 7/7 | p95, p99 trượt |
| Cache 1 s, lần 3 | 395.5 | 711 / 3674 / 8257 | 607 / 4953 | 13.2 | 15 | 0 | 7/7 | p95, p99 trượt |
| **Trung bình tắt cache** | **390.0** | 812 / 3811 / 8456 | 824 / 4663 | | | | | |
| **Trung bình cache 1 s** | **428.0** | 537 / 3245 / 9038 | 408 / 4780 | | | | | |

### Quét mức tải (mức 1000 VU, sau khi đã đăng nhập)

| Cấu hình | req/s (3 lần) | TB | Đăng ký p95 (ms, 3 lần) |
|---|---|---|---|
| Tắt cache | 698.7 / 609.9 / 583.5 | 630.7 | 1207 / 1262 / 1401 |
| Cache 1 s | 741.3 / 635.3 / 621.2 | 665.9 | 1018 / 1057 / 1359 |

Ở 250 và 500 VU hai cấu hình như nhau: khoảng 279 và 535–556 req/s, đăng ký p95 13–18 ms và 64–178 ms.

### Nhận xét

- **Cache có lợi nhưng nhỏ, chỉ thấy khi máy đã bão hòa.** Ở 1000 VU, bật cache tăng req/s khoảng 10 % ở lượt chính và 6 % khi quét. p50 luồng đăng ký giảm khoảng 1/3, p50 `GET /sections` giảm khoảng một nửa. p95 giảm nhẹ, còn p99 thì không cải thiện. Khoảng dao động giữa các lần chồng lên nhau, ví dụ lần 1 tắt cache tốt hơn lần 2 và 3 bật cache, nên chưa thể coi đây là kết luận chắc chắn.
- Ở cả hai cấu hình, lần sau đều chậm hơn lần trước. Vì không chạy xen kẽ, một phần chênh lệch có thể do máy Kaggle chậm dần theo thời gian chứ không phải do cache.
- **Điểm nghẽn là CPU**, không phải đọc DB. CPU toàn máy trung bình 85–89 %, đỉnh 100 %, Java dùng khoảng 2 trên 4 nhân, pool chỉ lên 21–22 kết nối. k6 cũng chạy trên cùng máy nên tranh CPU với API.
- **Bước đăng nhập ở đầu làm lượt chính tệ đi nhiều.** 1000 lần đăng nhập BCrypt dồn vào lúc tăng tải làm login p95 lên 11–17 s. Vì vậy p95 luồng đăng ký ở lượt chính là 2.9–5.2 s, so với khoảng 1.0–1.4 s ở lượt quét, khi đã đăng nhập xong. QC của lượt chính trượt chủ yếu vì giai đoạn này.
- Không có lỗi 5xx đáng kể. Chỉ có 1 lần 503 trong cả 6 lượt chính, đúng đường xử lý mới (hết kết nối thì trả 503), không có 500. Tỷ lệ lỗi không tính 409/422 là 0 %, và 7 bất biến đều đạt ở mọi lần.
- Khi bật cache, số 409 tăng (103 / 32 / 15, so với 12 / 11 / 0). Điều này khớp với việc danh sách `hasSeats=true` có thể cũ tới 1 s, nên k6 chọn trúng lớp vừa hết chỗ và nhận 409. Đây là hệ quả đã biết của cache, không phải lỗi.
- Muốn đạt 10 000 người dùng, cần giảm việc mỗi request tốn CPU trong transaction đăng ký (bước 3), tách k6 ra khỏi máy chạy API, và tránh đăng nhập dồn cùng lúc. Riêng cache chỉ giúp được một phần nhỏ.
