# Admission control ở tải đăng nhập và tải overlap

Hai phép đo ngày 01/12 so sánh `B-off` (không giới hạn đồng thời) với `B-on` (`ADMIT_LOGIN=3`, `ADMIT_WRITE=48`, `ADMIT_READ=32`). Mỗi cấu hình chạy ba lần trên commit `a82e8a4e3b292960b3a0e43af4089d33b8f5b31a`. Backend, PostgreSQL và k6 chạy chung trên máy Kaggle có 4 vCPU, 31,3 GB RAM. Môi trường dùng OpenJDK 21.0.12.1, PostgreSQL 16.15 và k6 0.54.0. Mỗi phép đo có warm-up 50 VU trong 20 giây. Các bảng ghi trung vị và khoảng nhỏ nhất–lớn nhất của ba lần chạy.

## Đăng nhập riêng ở 500 VU

`login.js` dùng 1.000 tài khoản mẫu, 36 lớp và 2.332 chỗ. Kịch bản tăng tải trong 15 giây, giữ tải 30 giây rồi giảm tải trong 15 giây, với `gracefulRampDown=5s`. Giá trị `login_window_s=42` trong cấu hình notebook không chi phối các stage cố định này. Mỗi lượt đo kéo dài 64,9–65,0 giây. [Cấu hình và số liệu B-login](../load/results/2026-12-01-B-login/)

| Chỉ số | B-off | B-on |
| --- | ---: | ---: |
| Đăng nhập thành công | 1.705 (1.660–1.712) | 1.456 (1.423–1.462) |
| Đăng nhập thành công/s | 26,2 (25,5–26,4) | 22,4 (21,9–22,5) |
| Thời gian tới token p50 (s) | 13,91 (12,93–14,09) | 4,04 (4,03–4,12) |
| Thời gian tới token p95 (s) | 16,19 (15,77–17,88) | 17,36 (17,20–17,46) |
| Lượt đăng nhập bỏ cuộc | 0 (0–0) | 624 (604–640) |
| Tỷ lệ đăng nhập bỏ cuộc (%) | 0,0 (0,0–0,0) | 30,0 (29,2–31,0) |
| Request nhận 429 (%) | 0,0 (0,0–0,0) | 82,8 (82,8–83,2) |
| Tổng request/s | 26,2 (25,5–26,4) | 130,7 (130,5–130,7) |
| p95 mỗi request (s) | 16,18 (15,77–17,88) | 0,125 (0,125–0,127) |

Với cùng thời lượng đo, B-on xử lý ít hơn 14,5% lượt đăng nhập thành công mỗi giây. Thời gian tới token p95 tăng khoảng 1,17 giây, nằm trong mức sai lệch 2,10 giây giữa các lần chạy. Token p50 giảm trong nhóm đã lấy được token. Khoảng 30% lượt đăng nhập ở B-on kết thúc sau sáu phản hồi 429 và nằm ngoài mẫu tính độ trễ tới token.

Tỷ lệ bỏ cuộc lấy từ `checks.fails / (checks.passes + checks.fails)` trong kết quả k6. B-on ghi nhận nhiều request hơn và p95 từng request thấp hơn vì k6 nhận 429 nhanh rồi gửi lại theo `Retry-After`. k6 xếp 429 vào nhóm phản hồi dự kiến và đếm từ chối riêng. Cả hai cấu hình có 0 lỗi 5xx, 0 request không phản hồi và đạt kiểm tra bất biến. Kết quả này chưa cho thấy lợi ích khi bật B cho tải đăng nhập riêng. Ba tiêu chí giữ B của phép đo rush đều cần số đo đăng ký, ngoài phạm vi của kịch bản này. [Bảng kết quả B-login](../load/results/2026-12-01-B-login/tables.md)

## Đăng nhập chồng lên đăng ký ở 3.000 VU

`full_scenario.js` dùng 3.000 tài khoản mẫu, 36 lớp và 2.332 chỗ. Cửa sổ login được rút từ 250 giây trong phép đo B-rush ngày 26/11 xuống 30 giây để hai luồng chồng lên nhau. Sau 30 giây tăng tải, kịch bản giữ tải 60 giây rồi giảm trong 30 giây, với `gracefulRampDown=10s`. VU chưa có token thử đăng nhập lại ở vòng sau. [Cấu hình và số liệu B-overlap](../load/results/2026-12-01-B-overlap/)

| Chỉ số | B-off | B-on |
| --- | ---: | ---: |
| VU có token / 3.000 | 2.785 (2.726–2.882) | 1.429 (1.395–1.473) |
| Tỷ lệ VU có token (%) | 92,8 (90,9–96,1) | 47,6 (46,5–49,1) |
| VU chưa có token | 215 (118–274) | 1.571 (1.527–1.605) |
| Thời gian tới token p95 (s) | 56,97 (56,94–57,19) | 18,07 (18,05–18,08) |
| Tổng request/s trong rush | 130,8 (93,8–158,1) | 785,8 (767,9–842,8) |
| Rush p95 (s) | 60,60 (59,27–60,72) | 0,389 (0,349–0,407) |
| Rush p99 (s) | 60,88 (60,03–60,95) | 0,599 (0,549–0,633) |
| Thời gian tới 201 p95 (s) | 5,96 (4,96–6,90) | 3,59 (3,52–3,68) |
| Enroll-201/s | 21,5 (14,7–25,4) | 132,1 (132,0–142,4) |
| Tổng phản hồi 201 | 1.964 (1.349–2.334) | 13.178 (13.152–14.158) |
| Request nhận 429 (%) | 0,0 (0,0–0,0) | 61,1 (59,7–61,3) |
| Lỗi (%) | 8,1 (1,6–11,0) | 0,0 (0,0–0,0) |
| Request không phản hồi | 1.297 (464–1.359) | 0 (0–0) |

Rush p95 **60,6 giây** của B-off phản ánh các request chạm ngưỡng timeout mặc định **60 giây của k6**. Log ghi nhiều dòng `request timeout` ở các endpoint phục vụ rush. Tổng cộng B-off có 3.120 request không phản hồi qua ba lượt chạy. Ở B-on, p95 xuống 0,389 giây trong mẫu đo không còn request mất phản hồi và có tỷ trọng lớn là phản hồi 429 trả nhanh. [Cấu hình timeout của k6](https://grafana.com/docs/k6/latest/javascript-api/k6-http/params/) · [Log k6 của lượt B-off có p95 60,6 giây](../load/results/2026-12-01-B-overlap/k6/run-B-off-3000-r2.txt) · [Số liệu từng lượt](../load/results/2026-12-01-B-overlap/runs.csv)

Độ phủ đăng nhập lấy số VU đã nhận token chia cho 3.000. Cột `Đăng nhập/s` của notebook lấy số token chia cho 30 giây, trong khi login tiếp tục diễn ra sau cửa sổ này. Vì vậy bảng dùng độ phủ đăng nhập. Thời gian tới token chỉ tính trong nhóm đã lấy được token. Mỗi VU có thể đăng ký, hủy rồi đăng ký lại, vì vậy `Enroll-201/s` đo tốc độ nhận phản hồi 201 của các VU đã vào được rush. [Kịch bản overlap](../load/results/2026-12-01-B-overlap/scripts/full_scenario.js)

Ở B-on, trung vị số phản hồi 429 riêng bước đăng nhập là 63.561. Ở B-off, CPU Java đạt 347,0% và CPU toàn máy đạt 97,5%. CPU PostgreSQL tăng từ 19,4% lên 70,7% khi bật B, cùng với nhiều lượt đăng ký thành công hơn. Cả hai cấu hình ghi nhận 0 lỗi 5xx. [Bảng kết quả và tài nguyên](../load/results/2026-12-01-B-overlap/tables.md)

### Đối chiếu điều kiện giữ B

| Điều kiện | B-off → B-on | Kết quả trong overlap |
| --- | --- | --- |
| Enroll-201/s không giảm | 21,5 → 132,1 | Đạt |
| p95 tới 201 giảm | 5,96 → 3,59 giây | Đạt |
| Rush p95 giảm | 60,6 → 0,389 giây | Đạt, mốc B-off chịu ảnh hưởng của timeout |
| Bảy bất biến dữ liệu đều PASS | PASS → PASS | Đạt ở cả sáu lượt chạy |

Ba điều kiện đầu là tiêu chí giữ B trong phép đo B-rush. Kiểm tra bất biến là yêu cầu chung của pha 2. B-on đáp ứng các điều kiện này trong overlap. Dù vậy, 52,4% VU chưa có token lúc kết thúc, so với 7,2% ở B-off. Các chỉ số đăng ký của B-on chủ yếu mô tả nhóm đã đăng nhập được. Hai phép đo hiện tại chưa đủ để quyết định giữ cấu hình `3/48/32` cho toàn luồng. Phép đo tiếp theo cần theo dõi thời gian để VU lấy token và hoàn thành đăng ký, đồng thời ghi số VU còn dang dở khi hết thời gian. [Tiêu chí giữ B](B-rush-report.md#nhận-xét-và-quyết-định) · [Yêu cầu pha 2](phase-2-scope.md)

Kịch bản k6 còn đặt ngưỡng p95 tới token dưới 2 giây. B-on vượt ngưỡng đó trong cả ba lượt overlap, với trung vị p95 tới token là 18,07 giây. Các ngưỡng k6 được báo cáo riêng với tiêu chí so sánh B-off và B-on. [Ngưỡng trong kịch bản](../load/results/2026-12-01-B-overlap/scripts/full_scenario.js) · [Kết quả k6 của B-on](../load/results/2026-12-01-B-overlap/k6/run-B-on-3000-r2.txt)

Ở B-rush ngày 26/11 với cửa sổ login 250 giây, cấu hình `3/48/32` giảm rush p95 từ 4,826 xuống 0,828 giây. Cấu hình này không đạt điều kiện về p95 tới 201, vì số đo tăng từ 4,714 lên 7,239 giây. `Enroll-201/s` giảm từ 193,4 xuống 160,1, trong mức sai lệch giữa các lần chạy. Hai phép đo dùng phiên Kaggle, commit và số tài khoản mẫu khác nhau, nên mỗi kết luận dựa trên so sánh B-on với B-off trong cùng phiên. [B-rush ngày 26/11](../load/results/2026-11-26-B-rush/tables.md)
