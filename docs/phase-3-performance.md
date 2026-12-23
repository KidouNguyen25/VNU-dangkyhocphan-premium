# Pha 3 — tải đăng nhập và đăng ký học phần

**Chưa đạt D6.** Trên máy 4 CPU dùng chung cho JVM, PostgreSQL và k6, 500 người dùng đồng thời đạt ngưỡng k6 cả ba lượt. Tại 1.000 người, cả ba bản đều vượt ngưỡng p99. Tại 10.000 người đăng nhập cùng lúc, phần lớn yêu cầu không đến được bước đăng ký. Đăng nhập trước có ích nhưng vẫn còn lỗi khi dồn tải.

## So sánh cùng máy

[Notebook riêng tư phiên bản 1](https://www.kaggle.com/code/tohuycsuet/vnu-dkhp-load-261221-0819-8a0679b6) chạy trên Intel Xeon 2,20 GHz với quota 4 CPU, heap tối đa 2 GiB. Mỗi bản có ba lượt, luân phiên thứ tự B0/B1/B2, B1/B2/B0 và B2/B0/B1. Mỗi cặp chạy 500 rồi 1.000 VU trên cùng JVM. Từng mức tăng tải 30 giây, giữ 60 giây, giảm 30 giây. Mỗi VU đăng nhập một lần rồi lặp đọc, đăng ký và hủy nếu thành công. Các cột dùng trung vị riêng của ba lượt, thời gian tính bằng ms.

| Bản | VU | HTTP/s | p95 | p99 | p95 đăng nhập | p95 đăng ký |
|---|---:|---:|---:|---:|---:|---:|
| B0 gốc 626916c | 500 | 585 | 590 | 1.728 | 5.202 | 624 |
| B1 sau pha 2 | 500 | 561 | 730 | 1.893 | 5.308 | 760 |
| B2 pha 3 minimal | 500 | 586 | 605 | 1.719 | 5.250 | 661 |
| B0 | 1.000 | 824 | 937 | 7.301 | 14.247 | 747 |
| B1 | 1.000 | 773 | 1.010 | 7.417 | 14.925 | 771 |
| B2 | 1.000 | 818 | 856 | 7.286 | 15.171 | 702 |

So với B0 ở 1.000 VU, B2 giữ 99,3% thông lượng, p95 HTTP giảm 8,6%, p99 gần như giữ nguyên. B2 đạt giới hạn hồi quy tương đối 5% cho ba chỉ số này. Mục tiêu tuyệt đối 1.000 HTTP/s, p95 HTTP dưới 600 ms, p99 dưới 5 giây, p95 đăng nhập dưới 3 giây và đăng ký dưới 500 ms đều chưa đạt. Ở 500 VU, B2 có hai lỗi kỹ thuật trong ba lượt. Không suy ra khác biệt có ý nghĩa thống kê chỉ từ ba lượt.

## Khi 10.000 sinh viên cùng truy cập

Mỗi lượt khởi động lại JVM và xóa dữ liệu giao dịch thử. Token lấy qua API đăng nhập thật, dùng riêng cho từng tài khoản. B0 và B2 chạy ba lượt mỗi kịch bản. Bảng dưới ghi B2. Lỗi tính theo các phản hồi k6 kiểm tra, gồm cả timeout và quá tải. Từ chối đúng nghiệp vụ như lớp đầy được tính riêng. Thành công là số phản hồi tạo đăng ký mới, tính theo yêu cầu, mỗi yêu cầu có thể gồm nhiều lớp.

| Kịch bản | HTTP | p95 ms | Lỗi | Lượt gửi đăng ký | Thành công |
|---|---:|---:|---:|---:|---:|
| Đã đăng nhập, có GET /me | 49.392 | 13.009 | 7,73% | 9.696 | 5.674 |
| 80% có JWT, 20% đăng nhập | 44.196 | 17.695 | 6,04% | 8.318 | 4.080 |
| Một lớp 100 chỗ | 10.000 | 21.116 | 17,07% | 10.000 | 100 |
| 500 lớp, mỗi đơn 5 lớp | 10.000 | 16.790 | 16,93% | 10.000 | 8.307 |
| D6 bắt buộc đăng nhập | 12.694 | 60.037 | 89,07% | 2 | 0 |

Cả 48 lượt qua 7 kiểm tra nhất quán dữ liệu. Cả 30 lượt 10.000 VU trượt ngưỡng k6. D6 yêu cầu đủ 50.000 HTTP, 10.000 lần gửi đăng ký, lỗi dưới 1%, p95 dưới 3 giây, p99 dưới 5 giây. B0 cũng trượt D6 với 88,09% lỗi. Ở B2 D6, JVM dùng trung bình gần 3,8 CPU, p95 kết nối riêng từng lượt từ 4,2 đến 7 giây. k6 đo thời gian kết nối riêng với HTTP duration. Cần đo lại với máy phát tải độc lập trước khi kết luận nguyên nhân của toàn bộ timeout.

## Kết quả chẩn đoán và cấu hình

- [JFR](../load/results/phase3/jfr.json) trên máy local 100 VU có 720/994 mẫu thực thi chứa BCrypt, 41 chứa Jackson và 18 chứa JDBC PostgreSQL. Các nhóm có thể trùng nhau. Phép đo gồm cả kịch bản chỉ đăng nhập. Trên Kaggle, bốn luồng lấy 10.000 JWT trong 384–390 giây, xấp xỉ 26 lần/giây. Phân bổ trong 15 phút cần trung bình 11,1 lần/giây. Nên mở cửa đăng nhập sớm và phân đợt, giữ BCrypt cost 10 và JWT 60 phút.
- [Bốn đợt local](../load/results/phase3/waves.csv) chạy một lượt mỗi mức, giới hạn 400 VU phát tải. Trong 30 và 60 giây chỉ 3.831 và 7.537 đăng nhập hoàn tất. k6 bỏ lượt khi hết VU, có thể lên lịch thêm một lượt sát biên thời gian. Trong 300 và 900 giây cả 10.000 hoàn tất, p95 lần lượt 68 và 65 ms. Không dùng kết quả máy local để cam kết công suất máy 4 CPU.
- [75 lượt local](../load/results/phase3/local.csv) cho thấy giới hạn 1/2/3/4/6/8 đăng nhập đồng thời cho trung vị 19/36/54/72/98/100 thành công trong 100 lần gửi một giây. Khi tắt giới hạn đạt 100. Ở tải hỗn hợp, mức 3 từ chối 14/20 đăng nhập. Giữ LOGIN_ADMISSION_ENABLED=false. Khi bật, LOGIN_MAX_CONCURRENT=3 và LOGIN_ACQUIRE_TIMEOUT_MS=100 giới hạn riêng từng JVM. Quá tải trả 503 kèm Retry-After 2 giây, vượt hạn mức tài khoản hoặc IP trả 429. Theo dõi registration.login.active và registration.login.rejected.
- Với đo SQL chi tiết, giảm mẫu access log từ 100% xuống 1% cho trung vị 4.413 lên 5.370 HTTP/s ở tải phân tán local. Giữ ACCESS_LOG_SAMPLE_PERCENT=1, vẫn ghi 401, 403, 5xx và yêu cầu từ 1 giây. OBSERVABILITY_MODE=standard là mặc định, detailed bật đo SQL, giao dịch và BCrypt, minimal tắt observation để thử nghiệm. dbMs=-1 nghĩa là không đo. Dùng standard khi vận hành. Pool 4–32 chưa cho kết quả nhất quán giữa thông lượng và độ trễ, giữ 20.
- [SQL lịch sử](../load/results/phase3/history.txt) trên PostgreSQL 16 đo 100 lần mỗi truy vấn cho một sinh viên đại diện mỗi nhóm. Các cột lần lượt là bộ chỉ mục, số lớp hiện tại, số kỳ cũ, dạng truy vấn, trung bình µs. Đọc bốn trường mất 58–60 µs so với 66–74 µs đọc đủ trường trên chỉ mục gốc. Chi phí gồm lập kế hoạch SQL động. Chưa thay chỉ mục hoặc bật đọc rút gọn mặc định. Kiểm tra trùng dùng tập hợp và bitmask, trung bình O(n + m) sau khi sắp m ID để khóa theo thứ tự. Giữ JDBC, một backend và ghi đồng bộ theo [kết quả pha 2](phase-2-performance.md).
- Muốn hoàn nguyên cấu hình, tắt giới hạn đăng nhập, chọn standard, khởi động lại API. Để đo như pha 2 chọn detailed và lấy mẫu 100%. Các công tắc này không đổi schema.

## Kiểm chứng

[Manifest](../load/results/phase3/manifest.json), [48 lượt](../load/results/phase3/trials.json) và [chỉ số mạng](../load/results/phase3/network.csv) không chứa token. B1 được lưu trong B1.zip cùng thư mục. B2 đo ở minimal trước khi chuyển dọn key hết hạn sang tác vụ nền 1.024 key/giây, sửa mô tả OpenAPI và giới hạn bộ phát login-wave. Để phục dựng đúng bản đã đo, áp dụng measured.patch bằng git apply trên bản sao riêng của cây nguồn. Bản cuối đã kiểm thử local, chưa chạy lại 48 lượt trên Kaggle.

```sh
python3 -B load/experiments/phase3.py report load/results/phase3
mvn -B -ntp -Dpg16=true -Dapi.version=1.44 -Dbench=true -Dk6=true package
mvn -B -ntp -Dapp.observability.mode=detailed -Dapp.auth.admission.enabled=true test
mvn -Dk6=true -Dtest=HttpLoadTest -Dvus=120 -Dmodes=preauth,mixed,hot-storm,spread-storm,login-wave -Dapp.observability.mode=minimal test
python3 load/scripts/phase3_local.py target/local-screen
python3 load/scripts/phase3_local.py target/local-waves --waves
mvn -Dtest=HttpLoadTest -Dk6=true -Dvus=100 -Dmodes=full,login,distributed -Dhold=8s -DmeasureOverload=true '-DargLine=-XX:StartFlightRecording=filename=target/phase3.jfr,settings=profile,dumponexit=true' test
python3 load/scripts/jfr_summary.py target/phase3.jfr
```

Cần JDK 21, Maven, Docker và k6. Chạy từng lệnh riêng vì cùng dùng target. Dùng thư mục kết quả mới cho mỗi lần đo. Chỉ chạy load/scripts/history_profile.sql trên DB thử đã nạp schema. Với Kaggle, lệnh dưới gửi notebook riêng tư và sử dụng quota tài khoản. Giữ giới hạn IP cao riêng trong môi trường thử.

```sh
python3 -B load/experiments/phase3.py run --owner "$KAGGLE_OWNER" --control-ref 626916c --output target/phase3-run --runtime 15000 --wait-seconds 15700
```
