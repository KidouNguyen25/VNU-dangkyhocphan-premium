# Báo cáo Phase 2

## B. Admission control — đo login

### Mục tiêu và cấu hình

Đo tác động của admission control lên luồng login, so sánh B-off với B-on (`ADMIT_LOGIN=3`, `ADMIT_WRITE=48`, `ADMIT_READ=32`, cấu hình tốt nhất của lượt B-rush ngày 26/11). Mỗi cấu hình chạy `3` lần ở `500` VU trên cùng commit `a82e8a4e3b292960b3a0e43af4089d33b8f5b31a`, nhánh `main`. Notebook dùng `login.js`, seed `1000` sinh viên, `36` lớp, `2332` chỗ; warm-up `50` VU trong `20` giây. `env.json` ghi `login_window_s` là `42` giây với `login_rate = 12`, nhưng `login.js` bỏ qua `LOGIN_WINDOW_S` và dùng stage cố định `15s` + `30s` + `15s` (`gracefulRampDown` `5s`). B-off dùng env rỗng `{}`.

Máy Kaggle có `4` vCPU và `31,3` GB RAM; backend chạy OpenJDK `21.0.12.1`, PostgreSQL `16.15`, k6 `0.54.0`. Các con số dưới đây là trung vị (nhỏ nhất–lớn nhất) của ba lần chạy. Bảng dữ liệu đầy đủ nằm trong [load/results/2026-12-01-B-login/](../load/results/2026-12-01-B-login/).

### Kết quả ở 500 VU

| Cấu hình | Đăng nhập/s | Token p50 (ms) | Token p95 (ms) | Bị từ chối (%) | Login thành công | Login bỏ cuộc | Tỷ lệ bỏ cuộc (%) | Lỗi (%) | 5xx | Không phản hồi | CPU Java (%) | Bất biến |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| B-off | 26,2 (25,5–26,4) | 13914,0 (12932,0–14094,5) | 16185,1 (15771,9–17876,0) | 0,0 (0,0–0,0) | 1705 (1660–1712) | 0 (0–0) | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | 385,4 | PASS |
| B-on | 22,4 (21,9–22,5) | 4040,5 (4026,0–4115,0) | 17358,0 (17196,2–17462,6) | 82,8 (82,8–83,2) | 1456 (1423–1462) | 624 (604–640) | 30,0 (29,2–31,0) | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | - | PASS |

`Tỷ lệ bỏ cuộc (%) = checks.fails / (checks.passes + checks.fails) × 100`, tính theo từng lần chạy rồi lấy trung vị (nhỏ nhất–lớn nhất). `Login thành công` lấy từ `logins` trong `runs.csv` và bằng `checks.passes`; `Login bỏ cuộc` lấy từ `checks.fails` trong `k6/*.json`.

`CPU Java (%)` của `B-on` ghi `-` vì bảng điểm nghẽn trong `tables.md` chỉ ghi biến thể mốc `B-off`.

Bảng cộng 3 lần ghi `0` cho `5xx` và `Không phản hồi` ở cả `B-off` và `B-on`.

### So với B-off

| Chỉ số | Mốc (B-off) | B-on | Thay đổi (%) | Sai lệch | Kết luận |
| --- | ---: | ---: | ---: | ---: | --- |
| Đăng nhập/s | 26,2 (25,5–26,4) | 22,4 (21,9–22,5) | -14,5% | 0,8 | kém hơn |
| Token p50 (ms) | 13914,0 (12932,0–14094,5) | 4040,5 (4026,0–4115,0) | -71,0% | 1162,5 | tốt hơn |
| Token p95 (ms) | 16185,1 (15771,9–17876,0) | 17358,0 (17196,2–17462,6) | +7,2% | 2104,1 | trong sai lệch |
| req/s | 26,2 (25,5–26,4) | 130,7 (130,5–130,7) | +398,1% | 0,8 | tốt hơn |
| p95 (ms) | 16184,6 (15769,9–17875,8) | 125,1 (124,9–126,9) | -99,2% | 2105,9 | tốt hơn |
| p99 (ms) | 16429,7 (16050,1–19490,7) | 138,8 (137,7–143,7) | -99,2% | 3440,6 | tốt hơn |
| blocked p95 (ms) | 34,1 (18,5–34,9) | 0,3 (0,3–0,3) | -99,1% | 16,4 | tốt hơn |
| Lỗi (%) | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | - | 0,0 | trong sai lệch |
| Số 5xx | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | - | 0,0 | trong sai lệch |
| Không phản hồi | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | - | 0,0 | trong sai lệch |
| Bị từ chối (%) | 0,0 (0,0–0,0) | 82,8 (82,8–83,2) | - | 0,5 | tham khảo |
| CPU PostgreSQL (%) | 1,8 (1,8–1,9) | 1,4 (1,3–1,4) | -25,7% | 0,1 | tham khảo |

`Token p50` (và `Token p95`) chỉ ghi nhận lượt login thành công (`200`). Ở `B-on`, có `624 (604–640)` lượt (`30,0 (29,2–31,0)%`) bỏ cuộc sau `6` lần bị `429`, không có trong `Token p50` và không bị tính vào `Lỗi (%)` (`429` không coi là lỗi). Vì vậy `Token p50` không dùng để kết luận.

### Nhận xét và quyết định

Ở 500 VU, chỉ số dùng được để so sánh là số `Login thành công` trong cùng thời lượng đo (`64,9–65,0` giây): `B-on` có `1456 (1423–1462)` so với `1705 (1660–1712)` của `B-off`, tương ứng `Đăng nhập/s` giảm `-14,5%` (`kém hơn`). `Token p95` là `17358,0 (17196,2–17462,6)` ms so với `16185,1 (15771,9–17876,0)` ms (`+7,2%`, `trong sai lệch`). `Tỷ lệ bỏ cuộc (%)` ở `B-on` là `30,0 (29,2–31,0)%`, cùng với `82,8 (82,8–83,2)%` request bị từ chối `429`; ở `B-off`, hai chỉ số này là `0,0 (0,0–0,0)%`. `Token p50` chỉ ghi nhận lượt login thành công (`200`) nên không dùng để kết luận.

`req/s` tăng `+398,1%` và `p95` request đơn giảm `-99,2%` chủ yếu do phản hồi `429` trả nhanh; `429` được `auth.js` đếm vào `rejected` và thử lại tối đa `5` lần, không tính là lỗi. `Lỗi (%)` là `0,0%`, `5xx` và `Không phản hồi` đều `0`, `Bất biến` `PASS`.

Không có ngoại lệ `databaseFailure` hay `internalFailure`: bảng lỗi 5xx ghi `0` cho cả hai, và không có bảng "Ngoại lệ trong app.log".

Repo chưa có tiêu chí giữ B riêng cho kịch bản login. Báo cáo không tự đặt tiêu chí và chưa chốt quyết định giữ/bỏ B cho login.

**Câu hỏi mở.** Cần nhóm xác định tiêu chí giữ B cho login trước khi kết luận.

### Giới hạn phép đo

Kết quả đại diện cho một phiên Kaggle, với backend, PostgreSQL và k6 chạy trên cùng một máy. `Bất biến` `PASS` ở mọi lượt. Phép đo này chưa phải final sweep Phase 2.

## B. Admission control — đo overlap

### Mục tiêu và cấu hình

Đo tác động của admission control lên tải có login chồng lên đăng ký, so sánh B-off với B-on (`ADMIT_LOGIN=3`, `ADMIT_WRITE=48`, `ADMIT_READ=32`, cấu hình tốt nhất của lượt B-rush ngày 26/11). Mỗi cấu hình chạy `3` lần ở `3000` VU trên cùng commit `a82e8a4e3b292960b3a0e43af4089d33b8f5b31a`, nhánh `main`. Notebook dùng `full_scenario.js`, seed `3000` sinh viên, `36` lớp, `2332` chỗ; warm-up `50` VU trong `20` giây. `LOGIN_WINDOW_S` bị ép xuống `30` giây (thay vì `250` giây như ở `3000` VU của lượt B-rush 26/11 ứng với tốc độ `12` login/s) để login dồn lại và chồng lên giai đoạn đăng ký. B-off dùng env rỗng `{}`.

Máy Kaggle có `4` vCPU và `31,3` GB RAM; backend chạy OpenJDK `21.0.12.1`, PostgreSQL `16.15`, k6 `0.54.0`. Các con số dưới đây là trung vị (nhỏ nhất–lớn nhất) của ba lần chạy. Bảng dữ liệu đầy đủ nằm trong [load/results/2026-12-01-B-overlap/](../load/results/2026-12-01-B-overlap/).

### Kết quả ở 3000 VU

| Cấu hình | req/s | Rush p95 (ms) | Rush p99 (ms) | Enroll-201/s | Tới 201 p95 (ms) | Token p95 (ms) | Bị từ chối (%) | Lỗi (%) | Không phản hồi | Bất biến |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| B-off | 130,8 (93,8–158,1) | 60599,7 (59272,5–60724,2) | 60878,4 (60028,6–60947,9) | 21,5 (14,7–25,4) | 5955,4 (4958,0–6899,6) | 56969,0 (56940,0–57191,5) | 0,0 (0,0–0,0) | 8,1 (1,6–11,0) | 1297,0 (464,0–1359,0) | PASS |
| B-on | 785,8 (767,9–842,8) | 389,3 (349,1–406,8) | 598,9 (549,3–633,3) | 132,1 (132,0–142,4) | 3591,4 (3519,0–3676,0) | 18072,9 (18054,8–18081,2) | 61,1 (59,7–61,3) | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | PASS |

`Không phản hồi` lấy từ bảng so sánh với mốc B-off; bảng cộng 3 lần ghi `3120,0` cho `B-off` và `0,0` cho `B-on`.

#### Độ phủ login và tổng đăng ký ở 3000 VU

| Cấu hình | VU có token / 3000 | VU chưa có token | Lượt gọi login | Login bị 429 | Enroll 201 (tổng) |
| --- | ---: | ---: | ---: | ---: | ---: |
| B-off | 2785 (2726–2882) — 92,8% (90,9–96,1%) | 215 (118–274) — 7,2% (3,9–9,1%) | 3117 (3112–3134) | 0 (0–0) | 1964 (1349–2334) |
| B-on | 1429 (1395–1473) — 47,6% (46,5–49,1%) | 1571 (1527–1605) — 52,4% (50,9–53,5%) | 11073 (10957–11115) | 63561 (62439–64087) | 13178 (13152–14158) |

`% VU có token = logins / 3000 × 100`; `VU chưa có token = 3000 - logins`; `% VU chưa có token = (3000 - logins) / 3000 × 100`. Các tỷ lệ được tính theo từng lần chạy rồi lấy trung vị (nhỏ nhất–lớn nhất). Nguồn: `runs.csv` và `k6/*.json`; `Lượt gọi login = login_duration_ms.count`, `Login bị 429 = rejected_login`, `Enroll 201 (tổng) = enroll_201`.

### So với B-off

| Chỉ số | Mốc (B-off) | B-on | Thay đổi (%) | Sai lệch | Kết luận |
| --- | ---: | ---: | ---: | ---: | --- |
| req/s | 130,8 (93,8–158,1) | 785,8 (767,9–842,8) | +500,9% | 74,9 | tốt hơn |
| Enroll-201/s | 21,5 (14,7–25,4) | 132,1 (132,0–142,4) | +515,7% | 10,7 | tốt hơn |
| p95 (ms) | 60599,7 (59272,5–60724,2) | 389,3 (349,1–406,8) | -99,4% | 1451,7 | tốt hơn |
| p99 (ms) | 60878,4 (60028,6–60947,9) | 598,9 (549,3–633,3) | -99,0% | 919,2 | tốt hơn |
| Tới 201 p95 (ms) | 5955,4 (4958,0–6899,6) | 3591,4 (3519,0–3676,0) | -39,7% | 1941,5 | tốt hơn |
| Token p50 (ms) | 30872,0 (30837,0–31015,5) | 7137,0 (7117,0–7147,0) | -76,9% | 178,5 | tốt hơn |
| Token p95 (ms) | 56969,0 (56940,0–57191,5) | 18072,9 (18054,8–18081,2) | -68,3% | 251,5 | tốt hơn |
| Đăng nhập/s | 92,8 (90,9–96,1) | 47,6 (46,5–49,1) | -48,7% | 5,2 | kém hơn |
| Lỗi (%) | 8,1 (1,6–11,0) | 0,0 (0,0–0,0) | -100,0% | 9,4 | trong sai lệch |
| Số 5xx | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | - | 0,0 | trong sai lệch |
| Không phản hồi | 1297,0 (464,0–1359,0) | 0,0 (0,0–0,0) | -100,0% | 895,0 | tốt hơn |
| blocked p95 (ms) | 40,3 (27,8–106,0) | 0,0 (0,0–0,0) | -99,9% | 78,2 | trong sai lệch |
| CPU PostgreSQL (%) | 19,4 (16,9–29,7) | 70,7 (70,0–75,9) | +265,0% | 12,8 | tham khảo |
| Tỷ lệ 201 (%) | 61,2 (59,3–61,5) | 99,7 (99,7–100,0) | +63,1% | 2,1 | tham khảo |
| Bị từ chối (%) | 0,0 (0,0–0,0) | 61,1 (59,7–61,3) | - | 1,6 | tham khảo |

### Cách đọc số liệu

(a) `full_scenario.js` chạy theo thời lượng cố định: `30s` (`LOGIN_WINDOW_S`) + `60s` + `30s`, `gracefulRampDown` `10s`; mỗi VU login 1 lần, nếu `login()` trả `null` thì `sleep(1)` rồi thử lại ở vòng lặp sau. `measured_s` là `91,8 (91,6–91,8)` giây ở `B-off` và `99,6 (99,4–99,8)` giây ở `B-on`. Kết thúc test, `B-on` vẫn còn `1571 (1527–1605)` VU chưa có token (`52,4% (50,9–53,5%)`), nghĩa là số liệu bị cắt cụt chứ không phải login chỉ chậm hơn.

(b) Cột `Đăng nhập/s` trong bảng do notebook tính bằng `logins / 30 s` (cell 6, hàm `run_once`), không phải tốc độ login thật vì login rải khắp lượt chạy; vì `3000 / 30 = 100`, trị số này bằng đúng `% VU có token` (`92,8` ↔ `92,8%`, `47,6` ↔ `47,6%`), cao hơn nhiều so với năng lực bcrypt đo ở `B-login` (`26,2` login/s).

(c) Mỗi VU đăng ký thành công (`201`) sẽ hủy (`DELETE`) rồi lặp lại nên tổng `enroll_201` của `B-on` (`13178 (13152–14158)`) vượt xa `2332` chỗ được seed. `Enroll-201/s` đo tốc độ quay vòng chỗ của các VU đã login, không phải số sinh viên được phục vụ.

### Nhận xét và quyết định

Về mặt trị số, `B-on` thỏa ba chỉ tiêu ở dòng 35 của [docs/B-rush-report.md](B-rush-report.md) (*enroll-201/s không thấp hơn, đồng thời p95 enrollment và rush tốt hơn*): `Enroll-201/s` tăng `+515,7%` từ `21,5 (14,7–25,4)` lên `132,1 (132,0–142,4)`; `Tới 201 p95 (ms)` giảm `-39,7%` từ `5955,4 (4958,0–6899,6)` xuống `3591,4 (3519,0–3676,0)`; `Rush p95 (ms)` (`p95 (ms)`) giảm `-99,4%` từ `60599,7 (59272,5–60724,2)` xuống `389,3 (349,1–406,8)` — tất cả theo bảng `So với B-off`. Tuy nhiên, tiêu chí này không bắt được việc `1571 (1527–1605)` trên `3000` VU (`52,4% (50,9–53,5%)`) không vào được hệ thống trong thời gian đo, nên **chưa thể kết luận `B-on` tốt hơn cho người dùng ở kịch bản overlap**.

Đánh đổi giữa `B-on` và `B-off` trong kịch bản này: `B-on` giữ cho nhóm VU đã đăng nhập (`1429 (1395–1473)` trên `3000` VU) có độ trễ thấp (`Rush p95 = 389,3 ms`, `Tới 201 p95 = 3591,4 ms`) và `0,0%` lỗi / `0,0` không phản hồi, bằng cách chặn khoảng một nửa số VU ở bước login (`63561 (62439–64087)` lượt bị `429`, `Bị từ chối = 61,1%`). `B-off` cho gần hết VU đăng nhập được (`2785 (2726–2882)` trên `3000` VU, `92,8%`), nhưng `Rush p95` là `60599,7 ms`, `Lỗi` `8,1%` và `1297,0` request không phản hồi (tổng 3 lần `3120,0`).

Ở `B-off`, `login_duration_ms.count` (`3117 (3112–3134)`) lớn hơn `logins` (`2785 (2726–2882)`) đúng `332 (230–408)` lượt mà `rejected_login` bằng `0 (0–0)` — đây là các lượt `login()` không nhận được `200` (khả năng do hết thời gian chờ), là một phần của nhóm lỗi ở `B-off`.

Điểm nghẽn `B-off` theo bảng điểm nghẽn `tables.md` là `CPU Java = 347,0%`, `CPU máy = 97,5%`, `CPU PostgreSQL = 19,4%`; khi bật B, `CPU PostgreSQL` tăng `+265,0%` lên `70,7%`.

Đối chiếu với `B-3-48-32` (và `B-off`) ở `3000` VU của lượt B-rush 26/11 trong [load/results/2026-11-26-B-rush/](../load/results/2026-11-26-B-rush/), cửa sổ login `250` giây. Đây là hai phiên Kaggle khác nhau: commit `749250759218d1800f7c1b84c5dd49a142c51a0b` so với `a82e8a4e3b292960b3a0e43af4089d33b8f5b31a`, seed `10000` sinh viên so với `3000` sinh viên.

| Chỉ số | B-off 26/11 | B-3-48-32 26/11 | B-off B-overlap | B-on B-overlap |
| --- | ---: | ---: | ---: | ---: |
| Enroll-201/s | 193,4 (182,4–224,6) | 160,1 (149,3–166,0) | 21,5 (14,7–25,4) | 132,1 (132,0–142,4) |
| Tới 201 p95 (ms) | 4713,8 (4713,7–5269,0) | 7239,0 (7089,8–7422,3) | 5955,4 (4958,0–6899,6) | 3591,4 (3519,0–3676,0) |
| Rush p95 (ms) | 4826,0 (4276,9–4840,2) | 828,0 (684,3–846,0) | 60599,7 (59272,5–60724,2) | 389,3 (349,1–406,8) |
| Token p95 (ms) | 99,0 (98,0–99,0) | 100,0 (98,0–101,0) | 56969,0 (56940,0–57191,5) | 18072,9 (18054,8–18081,2) |
| Bị từ chối (%) | 0,0 (0,0–0,0) | 62,3 (61,1–64,1) | 0,0 (0,0–0,0) | 61,1 (59,7–61,3) |
| Lỗi (%) | 0,0 (0,0–0,0) | 0,0 (0,0–0,0) | 8,1 (1,6–11,0) | 0,0 (0,0–0,0) |

Khi cửa sổ login là `250` giây (B-rush 26/11), `B-off` đạt `Enroll-201/s = 193,4` và `Tới 201 p95 = 4713,8 ms` còn `B-3-48-32` có `Enroll-201/s = 160,1` (`-17,2%`, `trong sai lệch`) và `Tới 201 p95 = 7239,0 ms` (`+53,6%`, `kém hơn`); nhưng khi ép cửa sổ login xuống `30` giây (B-overlap), `B-off` suy giảm mạnh (`Enroll-201/s` còn `21,5`, `p95` lên `60599,7 ms`, `Lỗi 8,1%`, `1297,0` không phản hồi) trong khi `B-on` bảo vệ được luồng đăng ký **cho nhóm VU đã đăng nhập** (`Enroll-201/s = 132,1`, `Tới 201 p95 = 3591,4 ms`, `p95 = 389,3 ms`, `Lỗi 0,0%`).

Trong phạm vi báo cáo này, chưa đổi `docker-compose.yml` (các toggle vẫn để `0`). Cần nhóm cân nhắc đánh đổi giữa hai chế độ tải, cùng điều kiện đo bổ sung về độ phủ login, trước khi quyết định cho final sweep.

`app.log` ghi nhận `0` `databaseFailure` và `0` `internalFailure` ở cả `B-off` và `B-on` (không có bảng "Ngoại lệ trong app.log").

**Câu hỏi mở.** Cần một phép đo đo được thời gian để toàn bộ VU đăng nhập và đăng ký xong (ví dụ kéo dài stage giữa của `full_scenario.js`, hoặc một preset riêng) trước khi chốt B cho kịch bản overlap.

### Giới hạn phép đo

Kết quả đại diện cho một phiên Kaggle cho mỗi preset, với backend, PostgreSQL và k6 chạy trên cùng một máy. `Bất biến` `PASS` ở mọi lượt. Phép đo này chưa phải final sweep Phase 2. So sánh với B-rush 26/11 là giữa hai phiên Kaggle khác nhau và khác số sinh viên seed `3000` so với `10000`.
