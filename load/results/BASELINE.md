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
