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
