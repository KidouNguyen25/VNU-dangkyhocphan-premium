## 5.2. Tác động của admission control lên đăng nhập và đăng ký

Nhóm so sánh cấu hình B-off với B-on, trong đó giới hạn số tác vụ đồng thời cho đăng nhập, ghi và đọc lần lượt là 3, 48 và 32. Mỗi cấu hình chạy ba lần trên cùng commit `a82e8a4` cho từng kịch bản. Backend, PostgreSQL và k6 chạy chung trên máy Kaggle 4 vCPU. Các số dưới đây là trung vị của ba lần chạy. [Thiết lập và số liệu chi tiết](B-login-overlap-report.md)

### 5.2.1. Đăng nhập riêng

Ở tải 500 người dùng ảo (VU), B-on giảm số lượt đăng nhập thành công từ 26,2 xuống 22,4 lượt/giây. Trong nhóm lấy được token, thời gian tới token p50 giảm từ 13,91 xuống 4,04 giây. p95 tăng từ 16,19 lên 17,36 giây, trong mức sai lệch giữa các lần chạy. Với B-on, 30,0% lượt đăng nhập bỏ cuộc sau sáu phản hồi 429. Các lượt bỏ cuộc nằm ngoài mẫu tính độ trễ tới token. Kết quả này chưa cho thấy cấu hình B-on cải thiện khả năng đăng nhập ở mức tải đã đo. [Kết quả B-login](../load/results/2026-12-01-B-login/tables.md)

### 5.2.2. Đăng nhập chồng lên đăng ký

Ở tải 3.000 VU, nhóm rút cửa sổ đăng nhập xuống 30 giây để các lượt đăng nhập tiếp tục diễn ra trong giai đoạn đăng ký. Với B-off, rush p95 60,6 giây phản ánh ngưỡng timeout 60 giây của k6. Tổng cộng 3.120 request không có phản hồi qua ba lần chạy B-off. B-on đưa rush p95 xuống 0,389 giây và không ghi nhận request không phản hồi. Ở cấu hình này, 61,1% request nhận 429. [Kết quả B-overlap](../load/results/2026-12-01-B-overlap/tables.md) · [Log timeout](../load/results/2026-12-01-B-overlap/k6/run-B-off-3000-r2.txt)

| Chỉ số | B-off | B-on |
| --- | ---: | ---: |
| Enroll-201/s | 21,5 | 132,1 |
| p95 thời gian tới 201 (s) | 5,96 | 3,59 |
| Rush p95 (s) | 60,6 | 0,389 |
| VU lấy được token | 2.785/3.000 (92,8%) | 1.429/3.000 (47,6%) |
| Kiểm tra bất biến dữ liệu | PASS | PASS |

B-on đạt cả ba điều kiện về đăng ký trong phép đo overlap. Thông lượng phản hồi 201 không giảm, p95 tới 201 giảm và rush p95 giảm. Bảy bất biến dữ liệu đều đạt ở cả hai cấu hình. Tuy nhiên, 52,4% VU ở B-on vẫn chưa lấy được token khi lượt đo kết thúc. Các VU đã đăng nhập có thể đăng ký và hủy nhiều lần, nên `Enroll-201/s` đo tốc độ phản hồi 201 trong nhóm này. [Tiêu chí đánh giá B](B-rush-report.md#nhận-xét-và-quyết-định)

Hai phép đo chưa đủ cơ sở để chọn B-on cho cấu hình cuối. Đánh giá tiếp theo cần theo dõi thời gian để VU lấy token và hoàn thành đăng ký, cùng tỷ lệ VU hoàn thành cả hai bước trong thời gian đo.
