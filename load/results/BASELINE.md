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

## Thử 10 000 VU ở máy local, 2026-12-09

Máy local có 16 CPU, Docker được cấp 8 GB. Commit `d426f48`, `enroll_only.js` với `STUDENTS=10000 VUS=10000 RAMP=250s HOLD=60s`, cache 1 s, `DB_POOL_SIZE=20`. k6 chạy trong Docker trên cùng máy. DB có 10 000 sinh viên nhưng vẫn chỉ 36 lớp với tổng 2332 chỗ. Kết quả gốc ở `load/results/local_10000vu.json`.

| Chỉ số | Kết quả |
|---|---|
| req/s trung bình | 1214 |
| Luồng đăng ký p50 / p95 / p99 / max | 3.2 s / **9.2 s** / **22.7 s** / 58 s |
| Đăng ký 201 / 409–422 | 126 746 / 143 619 (53 % bị từ chối nghiệp vụ, vì 10 000 người tranh 2332 chỗ) |
| Lỗi không tính 409/422 | **0.28 %** (1891 request) |
| 503 từ API (hết kết nối DB) | 586 |
| Bất biến | 7/7, không bản ghi `PROCESSING` |
| CPU API trung bình / đỉnh | 414 % / 1262 % |
| CPU PostgreSQL trung bình / đỉnh | 177 % / 468 % |

Phân loại 5980 request k6 báo lỗi:

- **5396 lần `dial: i/o timeout`**, trong đó 4268 là đăng nhập, tập trung trong phút 04:08–04:10, lúc số VU vượt khoảng 6000–8000. API không nhận kịp kết nối TCP mới, vì Tomcat mặc định chỉ nhận tối đa 8192 kết nối và có hàng chờ accept ngắn. Ngoài ra, 10 000 VU mở 10 000 kết nối keep-alive cùng lúc.
- 420 lần `connection reset by peer` và 164 lần hết 60 s chờ.

Nhận xét:

- **Không đạt ngưỡng** p95 < 3 s và p99 < 5 s. Tuy vậy hệ thống **không sập**: dữ liệu đúng, 99.7 % request có trả lời, và API trả 503 khi hết kết nối DB, không có 500.
- Điểm gãy đầu tiên là **tầng kết nối HTTP và đăng nhập**, chưa phải DB. Lượt tiếp theo nên thử tăng `server.tomcat.max-connections` và `accept-count`, và giãn đăng nhập hơn nữa.
- Kết quả 409 cao là do dữ liệu mẫu chỉ có 2332 chỗ. Muốn mô phỏng 10 000 sinh viên sát thực tế thì seed cần nhiều lớp hơn.
- Sau lượt này đã sửa `enroll_only.js`: DELETE giờ dùng tag `name` cố định. Trước đó, mỗi `enrollmentId` tạo một chuỗi số đo riêng trong k6, lên tới hơn 400 000 chuỗi, làm k6 tốn bộ nhớ.

### Sau khi tăng giới hạn kết nối Tomcat

Đặt `TOMCAT_MAX_CONNECTIONS=20000`, `TOMCAT_ACCEPT_COUNT=2048`, `TOMCAT_THREADS_MAX=200`. Hai giá trị đầu mặc định của Spring Boot là 8192 và 100. Chạy lại cùng máy, cùng tham số, kết quả gốc ở `load/results/local_10000vu_tomcat.json`.

| Chỉ số | Trước | Sau |
|---|---|---|
| req/s | 1214 | **1392** (+15 %) |
| Luồng đăng ký p50 / p95 / p99 / max | 3.2 / 9.2 / 22.7 / 58 s | 3.0 / **7.3** / **17.6** / 36 s |
| Đăng ký 201 | 126 746 | 141 630 |
| Lỗi không tính 409/422 | 0.28 % (1891) | **0.05 %** (434) |
| `dial: i/o timeout`, `connection reset` | 5396 và 420 | **0** |
| 503 do hết kết nối DB | 586 | 462 |
| CPU API trung bình / đỉnh | 414 % / 1262 % | 438 % / 1442 % |
| Bất biến | 7/7 | 7/7 |

Nhận xét:

- Lỗi kết nối TCP biến mất hoàn toàn. Lỗi còn lại gần như chỉ là 503 khi pool 20 kết nối DB không kịp phục vụ, và client có thể gửi lại với cùng `Idempotency-Key`.
- p95 và p99 vẫn trượt ngưỡng. Điểm nghẽn giờ là **thời gian chờ pool DB** và CPU cho đăng nhập, không còn là khâu nhận kết nối.

## Kaggle 10 000 VU, 2026-12-09

Notebook `loadtest_kaggle.ipynb`, commit `c3b5db9`, `enroll_only.js`, 10 000 SV, `DB_POOL_SIZE=20`, cache 1 s, `TOMCAT_MAX_CONNECTIONS=20000`, `TOMCAT_ACCEPT_COUNT=2048`. Máy 4 CPU, 31 GB RAM. k6, API và PostgreSQL chạy chung máy. Dữ liệu gốc ở `load/results/kaggle/10000vu_1/`.

### Lượt chính (10 000 VU, tăng tải 250 s, giữ 60 s)

| Chỉ số | Kết quả |
|---|---|
| req/s trung bình / đỉnh | 184 / 1266 |
| Luồng đăng ký p50 / p95 / p99 | 2.2 s / **60.5 s** / **88.3 s** |
| Đăng nhập p50 / p95 | **53.8 s** / 76.1 s, 35 % lượt đăng nhập không thành công |
| Request hết 60 s chờ của k6 (status 0) | **25 341 / 103 282 (24.5 %)** |
| `dial timeout` / `connection reset` | 0 |
| 503 do hết kết nối DB | 105 |
| CPU toàn máy trung bình / Java trung bình | 96 % / 308 % |
| Bất biến | 7/7, không bản ghi `PROCESSING` |

### Quét mức tải

| VU | req/s | p50 / p95 / p99 (s) | Lỗi | Bất biến |
|---|---|---|---|---|
| 2 500 | 544.5 | 1.6 / 7.8 / 19.3 | 0 % | PASS |
| 5 000 | 496.1 | 2.9 / 20.0 / 28.4 | 0 % | PASS |
| 10 000 | 402.9 | 3.3 / 56.5 / 62.3 | 3.6 % | PASS |

Nhận xét:

- **Máy 4 CPU không chịu nổi 10 000 VU.** Thông lượng không tăng mà còn **giảm** khi thêm VU: 630–666 req/s ở 1000 VU, xuống 545, 496, rồi 403 req/s. Đây là dấu hiệu sụp đổ do quá tải. Máy vẫn tốn CPU cho những request mà client đã bỏ sau 60 s, và hàng đợi càng dài thì càng nhiều việc bị phí.
- **Đăng nhập chiếm phần lớn CPU.** 10 000 lần băm BCrypt trong 250 s tăng tải làm login p50 lên 54 s. Lượt chính có thông lượng trung bình chỉ 184 req/s, vì phần lớn thời gian máy chỉ làm đăng nhập.
- **Tăng giới hạn Tomcat có tác dụng.** Không còn lỗi kết nối TCP nào. Lỗi chuyển hết sang dạng chờ quá 60 s.
- **Dữ liệu vẫn đúng.** Bất biến 7/7 ở mọi mức. 1347 đăng ký còn lại là của các VU bị dừng giữa lúc đăng ký và hủy khi hết giờ, và các bất biến vẫn khớp.
- So với máy 16 CPU ở local (cùng commit, p95 7.3 s, lỗi 0.05 %), giới hạn ở đây là phần cứng. Muốn chịu được 10 000 người dùng cần nhiều CPU hơn, hoặc tách k6 ra máy khác. Ngoài ra cần giảm chi phí đăng nhập, ví dụ giảm cost BCrypt hoặc giới hạn số lượt đăng nhập xử lý đồng thời, và **giới hạn hàng đợi**: trả 503 sớm thay vì để request chờ tới 60 s.

## So với pha 1: `full_scenario.js` trên Kaggle, 2026-12-11

Notebook `loadtest_kaggle.ipynb`, nhánh `feature/duckysayhello` (commit `55918c7`), `full_scenario.js`, 1000 VU, 1000 SV, cache 1 s, `DB_POOL_SIZE=20`, Tomcat 20000/2048. Máy 4 CPU, k6, API và PostgreSQL chạy chung máy, giống pha 1. Số pha 1 lấy từ `docs/load-test-report.md` (commit `8ae5d7e`). Dữ liệu gốc ở `load/results/kaggle/full_scenario/`.

### Lượt chính 1000 VU

| Chỉ số | Pha 1 | Pha 2 | Chênh |
|---|---|---|---|
| Tổng yêu cầu | 13 863 | 14 617 | +5 % |
| req/s trung bình / đỉnh | 114.6 / 355 | 121.8 / 395 | +6 % |
| p95 / p99 toàn hệ thống | 13 418 / 16 289 ms | 12 577 / 15 299 ms | −6 % |
| Đăng nhập p50 / p95 | 10 633 / 16 227 ms | 9 956 / 15 266 ms | −6 % |
| Lỗi | 0.03 % (1 lỗi 500, 3 lỗi 503) | 0 % | |
| CPU toàn máy TB / Java TB | 98.0 % / 347 % | 96.8 % / 346 % | |
| Bất biến | PASS | PASS (7/7, 0 `PROCESSING`) | |

### Quét 50–500 VU

| VU | p95 pha 1 (ms) | p95 pha 2 (ms) | req/s pha 1 | req/s pha 2 | Đạt QC pha 2 |
|---|---|---|---|---|---|
| 50 | 137 | 128 | 86.6 | 87.3 | ĐẠT |
| 100 | 1 795 | 1 569 | 115.3 | 120.5 | ĐẠT |
| 150 | 3 194 | 3 127 | 124.2 | 127.1 | KHÔNG ĐẠT |
| 200 | 4 120 | 4 018 | 130.9 | 136.0 | KHÔNG ĐẠT |
| 250 | 5 363 | 5 182 | 136.7 | 138.7 | KHÔNG ĐẠT |
| 300 | 5 853 | 5 902 | 130.3 | 143.2 | KHÔNG ĐẠT |
| 350 | 6 391 | 6 226 | 138.3 | 142.1 | KHÔNG ĐẠT |
| 400 | 6 707 | 6 511 | 140.3 | 144.0 | KHÔNG ĐẠT |
| 450 | 7 216 | 7 016 | 139.8 | 144.1 | KHÔNG ĐẠT |
| 500 | 7 775 | 7 311 | 137.0 | 143.6 | KHÔNG ĐẠT |

Mức tải chịu được: 100 VU ở cả hai pha.

Nhận xét:

- **Với cách đo của pha 1, pha 2 chỉ nhanh hơn khoảng 3–6 %**, và không dời được điểm gãy (vẫn 100 VU). Khoảng chênh này nhỏ hơn độ dao động giữa các lần chạy Kaggle: ba lần chạy 1000 VU ở pha 1 cho p95 từ 12.5 s đến 18.7 s. Vì vậy chưa thể khẳng định đây là cải thiện thật.
- Lý do: `full_scenario.js` đăng nhập lại ở mỗi vòng, nên khoảng một phần năm số yêu cầu là băm BCrypt, và phần này chiếm gần hết CPU (máy 97 %, Java 346 %). Các thay đổi pha 2 (cache `GET /sections` và `/registration`, 503 + `Retry-After`, giới hạn Tomcat) nằm ở luồng đăng ký, không chạm vào đăng nhập. Luồng đăng ký phải chờ CPU chung nên cũng chậm theo (p95 9.8 s).
- Cải thiện của pha 2 chỉ thấy khi đo riêng luồng đăng ký bằng `enroll_only.js`: cache 1 s tăng 390 lên 428 req/s ở 1000 VU (mục Kaggle có và không có cache). Sau khi hết pha đăng nhập ở lượt 10 000 VU, luồng đăng ký đạt khoảng 970 req/s, p95 2.3 s.
- Muốn `full_scenario.js` cải thiện rõ thì phải giảm chi phí đăng nhập (cost BCrypt, giới hạn đăng nhập đồng thời) hoặc thêm CPU. Phần đăng nhập không thuộc phạm vi luồng đăng ký.

## Kaggle 4 vCPU: tách riêng từng thay đổi, `full_scenario.js` 1000 VU, 2026-12-15

Kernel `load/kaggle_ablation/bench.py`, commit `4af3ab7`. 10 cấu hình × 3 lượt lặp, xen kẽ theo thứ tự xáo trộn; trước mỗi lần chạy xóa dữ liệu đăng ký và khởi động lại backend. Chỉ số chính: **lượt đăng ký thành công (201) mỗi giây**. Δ là trung vị và khoảng thấp nhất đến cao nhất của hiệu ghép cặp theo lượt lặp. Dữ liệu gốc ở `load/results/kaggle/ablation/`.

- L: `LOGIN_MAX_CONCURRENT=4`, `LOGIN_WAIT_MS=0`
- Q: `TOMCAT_THREADS_MAX=100`, `DB_CONNECTION_TIMEOUT_MS=2000`
- C: `CACHE_TTL_MS=3000`
- S: gộp truy vấn đăng ký/hủy thành một câu SQL

| Thay đổi | Bật riêng, Δ đăng ký thành công/giây | Giữ trong bản ghép đủ bốn, Δ đăng ký thành công/giây | Kết luận |
|---|---|---|---|
| L | −6.49 [−7.00 đến −5.73] | −7.18 [−7.76 đến −6.18] | Có hại. Đăng nhập thành công chỉ còn 2.7 %, 88 % request là 503 |
| Q | +0.27 [−0.38 đến +0.54] | −0.01 [−0.36 đến +0.09] | Không đổi thông lượng; bật riêng p95 −1.8 s |
| C | −0.40 [−0.74 đến +0.59] | −0.27 [−0.31 đến +0.13] | Trong nhiễu; p95 đăng ký −1.0 s |
| S | −0.03 [−0.35 đến +0.86] | −0.22 [−0.55 đến +0.15] | Trong nhiễu; p95 đăng ký −0.7 s |

Gốc: 25.5 lượt đăng ký thành công/giây, p95 12.9 s, đăng nhập thành công 100 %. Q+C+S (không L): 25.8/giây (Δ +0.37 [+0.29 đến +0.40]), p95 11.6 s (Δ −1.9 s [−2.2 đến −0.3]). Bất biến 7/7 và 0 bản ghi `PROCESSING` ở cả 30 lần chạy.

## Kaggle 4 vCPU: vòng 2, chi phí đăng nhập, `full_scenario.js` 1000 VU, 2026-12-15

Kernel `load/kaggle_ablation/bench2.py`, commit `5df3c70` (nhánh `feature/duckysayhello`). Gốc = Q+C+S của vòng 1. Mỗi tài khoản có hash riêng (salt riêng). 8 cấu hình × 3 lượt lặp, chạy xen kẽ. Dữ liệu gốc ở `load/results/kaggle/ablation2/`. Giải thích kỹ thuật ở `docs/phase-2-performance.md`.

- V: `LOGIN_VERIFY_CACHE_TTL_MS=600000`
- B: hash cost 8, `BCRYPT_COST=8`
- W: `LOGIN_MAX_CONCURRENT=4`, `LOGIN_WAIT_MS=30000`, `TOMCAT_THREADS_MAX=1200`

| Thay đổi | Bật riêng, Δ đăng ký thành công/giây | Giữ trong bản ghép đủ ba, Δ đăng ký thành công/giây | Kết luận |
|---|---|---|---|
| V | **+101.04** [+98.74 đến +111.78] | **+58.40** [+56.88 đến +69.17] | Tác dụng lớn nhất; p95 13.1 → 2.8 s |
| B | +43.96 [+40.70 đến +46.22] | +3.51 [−0.23 đến +16.12] | Rõ khi đứng riêng, nhỏ khi đã có V; cần quyết định bảo mật |
| W | −2.02 [−2.17 đến −1.18] | −42.91 [−45.03 đến −40.06] | Có hại: p95 30 s, 10 % đăng nhập hết hạn chờ |

| Cấu hình | Đăng ký thành công/giây | req/s | p95 / p99 | Lỗi |
|---|---|---|---|---|
| Gốc (Q+C+S) | 24.1 | 123.1 | 13.1 s / 14.8 s | 0 % |
| +V | 124.9 | 624.3 | 2.8 s / 7.6 s | 0 % |
| +B | 68.1 | 341.7 | 3.3 s / 4.0 s | 0 % |
| **V+B** | **174.4** | **871.9** | **1.2 s / 1.6 s** | **0 %** |

V+B so với gốc: Δ +150.3 [+148.8 đến +157.7] lượt/giây, p95 −11.9 s. Bất biến 7/7 và 0 `PROCESSING` ở cả 24 lần chạy.

## Kaggle 4 vCPU: vòng 3, JVM, luồng, log, pool, `full_scenario.js` 1000 VU, 2026-12-15

Kernel `load/kaggle_ablation/bench3.py`, nhánh `feature/duckysayhello`, Java 21.0.12. Gốc = V+B trên Q+C+S (vòng 2). 10 cấu hình × 3 lượt lặp, xen kẽ. Dữ liệu gốc ở `load/results/kaggle/ablation3/`.

- J: `-XX:+UseParallelGC -Xms2g -Xmx2g` (thay G1 mặc định)
- T: `SPRING_THREADS_VIRTUAL_ENABLED=true`
- G: `LOGGING_LEVEL_VN_EDU_VNU_REGISTRATION_API=WARN` (bỏ dòng log INFO mỗi request)
- P: `DB_POOL_SIZE=10`

| Thay đổi | Bật riêng, Δ đăng ký thành công/giây | Giữ trong bản ghép đủ bốn | Kết luận |
|---|---|---|---|
| J | **+14.26** [+9.41 đến +18.06] | −5.92 [−14.78 đến −3.19]* | Tăng 8 %; p95 −0.12 s |
| T | **−167.93** [−170.92 đến −161.25] | −182.67 [−189.73 đến −175.44] | Hệ thống gần như đứng: p95 60 s, CPU chỉ 20 % |
| G | −1.26 [−9.72 đến +7.71] | −6.00 [−6.05 đến −0.12]* | Trong nhiễu |
| P | −2.39 [−7.55 đến +2.92] | −0.64 [−4.84 đến +7.89]* | Trong nhiễu |

\* Bản ghép đủ bốn có T nên gần như đứng (4.8 lượt/giây); cột này không dùng được cho J, G, P. Thay vào đó, J+G+P (không T) so với gốc: Δ +13.96 [+10.63 đến +17.93], gần bằng J bật riêng.

| Cấu hình | Đăng ký thành công/giây | req/s | p95 / p99 |
|---|---|---|---|
| Gốc (V+B+Q+C+S) | 173.5 | 867.5 | 1.21 s / 1.68 s |
| **+J** | **188.1** | **940.4** | **1.08 s / 1.46 s** |
| J+G+P | 187.5 | 937.6 | 1.01 s / 1.48 s |

T gây đứng vì `TtlCache.get` gọi truy vấn DB bên trong `synchronized (slot)`. Trên Java 21, virtual thread chờ trong `synchronized` bị ghim (pin) vào một trong 4 luồng mang; vài chục request `GET /sections` cùng chờ một slot là ghim hết 4 luồng mang, các virtual thread đang giữ kết nối DB không được chạy tiếp, nên mọi request chờ tới hết hạn. Bất biến 7/7 và 0 `PROCESSING` ở cả 30 lần chạy.

## Kaggle 4 vCPU: vòng 4, virtual threads sau khi đổi sang ReentrantLock, `full_scenario.js` 1000 VU, 2026-12-17

Kernel `load/kaggle_ablation/bench4.py`, commit `497e59a` (`TtlCache`, `MemoryRateLimiter` dùng `ReentrantLock`), Java 21.0.12. Gốc = V+B+Q+C+S + ParallelGC (cấu hình tốt nhất vòng 3). 4 cấu hình × 4 lượt lặp, xen kẽ. Dữ liệu gốc ở `load/results/kaggle/ablation4/`.

- T: `SPRING_THREADS_VIRTUAL_ENABLED=true`
- W: `LOGIN_MAX_CONCURRENT=4`, `LOGIN_WAIT_MS=30000` (luồng thường vẫn `TOMCAT_THREADS_MAX=100`)

| Thay đổi | Bật riêng, Δ đăng ký thành công/giây | Giữ trong bản ghép (T+W so với bản chỉ có thay đổi kia) | Kết luận |
|---|---|---|---|
| T | −25.11 [−28.88 đến −17.75] | −26.14 [−30.07 đến −23.08] | Không còn đứng nhưng chậm hơn: khoảng 1100 lỗi 503 hết kết nối DB, p99 +0.86 s |
| W | **+6.54** [+4.75 đến +9.27] | +6.81 [−6.46 đến +11.37] | Tăng nhẹ nhưng đều ở cả 4 lượt; p95 −0.11 s, p99 −0.16 s |

| Cấu hình | Đăng ký thành công/giây | req/s | p95 / p99 | Lỗi |
|---|---|---|---|---|
| Gốc | 217.9 | 1090.1 | 0.79 s / 1.16 s | 0 % |
| **+W** | **225.7** | **1130.1** | **0.70 s / 0.98 s** | **0 %** |
| +T | 195.0 | 1096.7 | 1.11 s / 2.01 s | 0.65 % |

Gốc vòng 4 có cùng cấu hình với +J của vòng 3 (188.1/giây) nhưng đạt 217.9/giây. Hai vòng chạy ở hai phiên Kaggle khác nhau, nên không tách được phần chênh do đổi sang `ReentrantLock` và phần do máy; chỉ so sánh trong cùng một vòng. Bất biến 7/7 và 0 `PROCESSING` ở cả 16 lần chạy.

Virtual threads chậm hơn vì không còn giới hạn 100 luồng: mọi request của 1000 VU vào cùng lúc và tranh 20 kết nối DB, request chờ quá `DB_CONNECTION_TIMEOUT_MS=2000` nhận 503. Với luồng thường, 100 luồng đóng vai hàng đợi có giới hạn.
