# Cải tiến đăng nhập pha 2

## Cache đợt đăng ký khi đăng nhập

Để đo JWT + Cache như trên Kaggle, đặt các biến sau trong file `.env` của Docker Compose
hoặc trong môi trường chạy Java.

```dotenv
LOGIN_PERIOD_CACHE=true
LOGIN_PERIOD_CACHE_TTL=1s
AUTH_BCRYPT_ENABLED=false
```

Tạo lại container API hoặc khởi động lại ứng dụng sau khi đổi cấu hình.
Dùng `full_scenario_phase2.js` cho JWT + Cache và `full_scenario.js` cho Cache-only.
Tắt `LOGIN_PERIOD_CACHE` để đo JWT-only với kịch bản pha 2.
Notebook Kaggle cũ tự chèn mã cache vào dataset cũ. Khi dùng mã nguồn này, bỏ bước chèn mã đó.

Cache mặc định tắt để giữ hành vi cũ. TTL phải dương, tính từ lúc ghi. Caffeine lưu cả kết quả
không có đợt mở. Chỉ login đọc cache. Xem thông tin và đăng ký học phần vẫn đọc trực tiếp.
Sau khi giao dịch cập nhật đợt đăng ký thành công, ứng dụng xóa cache trong JVM hiện tại.
Thay đổi trực tiếp ở DB hoặc từ JVM khác có thể chưa được thấy cho đến khi hết TTL.

## Dùng lại JWT

Pha 1 đã phát JWT hạn 60 phút. Kịch bản mới `load/k6/full_scenario_phase2.js`
giữ token riêng cho từng VU, dùng `expiresIn` để làm mới trước hạn 5 giây,
xóa token khi API trả 401. Khi đăng nhập thất bại, backoff tăng dần tối đa 30 giây
cộng jitter và tôn trọng Retry-After. Không cache mật khẩu hoặc kết quả bcrypt.

Giữ nguyên `load/k6/full_scenario.js` và `load/k6/login.js` để bảo toàn các kịch bản cũ.
Kịch bản mới cũng sửa ACCOUNT_OFFSET và kiểm tra đủ tài khoản, ghi cả mẫu thành công
và thất bại vào error_rate của request nghiệp vụ. Đăng nhập có metric riêng:
login_error_rate, login_rejected_rate, login_success_duration_ms, login_successes.
Không gắn alias name=login để notebook cũ vẫn nhận diện URL endpoint.

```bash
k6 run -e VUS=1000 -e STUDENT_PASSWORD=<mat-khau-seed> load/k6/full_scenario_phase2.js
```

Thời lượng giữ 30s ramp-up, 60s giữ tải, 30s ramp-down. Cần đủ tài khoản riêng cho mỗi VU.
`LOGIN_EVERY_ITERATION=true` bật hành vi đăng nhập mỗi vòng trong kịch bản mới để đối chứng;
đây không phải bản script pha 1 nguyên vẹn vì vẫn có backoff và sửa metric.

## Chỉ giới hạn xác thực bcrypt

`BoundedPasswordVerifier` bọc PasswordVerifier.matches, không bọc toàn AuthService.login.
Chỉ các lời gọi kiểm mật khẩu (kể cả dummy hash cho tài khoản không tồn tại) giữ permit.
Truy vấn tài khoản trước đó, kiểm tra đợt đăng ký và ký JWT không giữ permit bcrypt.
Không giữ kết nối DB trong lúc chờ semaphore; truy vấn tài khoản đã trả về trước matches.

Hai semaphore giới hạn tổng tác vụ đang chạy/chờ và số tác vụ thực sự chạy. Hàng chờ
hữu hạn dùng servlet thread hiện có; không tạo executor hay thread mới. Quá tải hoặc
chờ quá hạn trả 503 BCRYPT_BUSY, Retry-After: 1. Luôn hoàn trả permit sau lỗi, timeout,
hoặc interrupt. bcrypt cost vẫn là 10; không thay AuthService hay nghiệp vụ đăng ký/hủy.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| AUTH_BCRYPT_ENABLED | true | false để tắt giới hạn khi đo đối chứng |
| AUTH_BCRYPT_MAX_CONCURRENT | 8 | Số lượt xác thực mật khẩu chạy đồng thời |
| AUTH_BCRYPT_QUEUE_CAPACITY | 16 | Số lượt chờ tối đa |
| AUTH_BCRYPT_MAX_WAIT | 200ms | Thời gian chờ lượt chạy tối đa |

Các biến được truyền vào Docker Compose và application.yml. Spring Boot chạy trực tiếp
không tự đọc .env; đặt biến trong shell/IDE. Mức 8 chỉ là giá trị khởi đầu, chưa tối ưu
trên project mới; cần thử tắt/4/8/16 trên cùng máy. Semaphore không tạo thêm năng lực CPU.

## Đo trước–sau

- Đánh giá backend: cùng script pha 1 nguyên vẹn, tắt/bật giới hạn bcrypt. Chỉ số lỗi
  lấy từ HTTP status thô vì error_rate của script cũ có lỗi mẫu số.
- Đánh giá JWT: tắt giới hạn bcrypt, so sánh đăng nhập mỗi vòng/dùng lại JWT trên kịch bản
  mới. Không coi giảm số lần login trong workload là làm endpoint login nhanh hơn.
- Đo gộp chỉ sau khi đã đo riêng. Dùng cùng dữ liệu, phần cứng, mức tải, thời lượng;
  reset DB thử nghiệm trước mỗi mức và chạy 7 bất biến sau mỗi lượt. Không reset DB triển khai.
- Ghi p50/p95/p99, thông lượng thành công, tỷ lệ 429/503, CPU/RAM. Không kết luận tốt
  hơn chỉ vì 503 trả nhanh. Mã mới không tự biến backend hiện tại thành commit pha 1;
  baseline nguyên bản cần checkout/build commit pha 1 riêng.

## Kiểm tra

```bash
node --test load/tests/auth-session.test.cjs
./mvnw test
```

Không có số đo hiệu năng mới chỉ từ việc các kiểm thử PASS. Notebook và ZIP Kaggle cũ
trong chat được tạo cho repo trước, không dùng chúng để đo bản thay đổi mới này.

Kết quả kiểm tra khi triển khai ngày 11/12/2026: 6 kiểm thử Node và 19 kiểm thử Java
không cần DB đều PASS; biên dịch Java thành công. Lệnh test toàn bộ trả lỗi vì PostgreSQL
nhúng không khởi động trong 10 giây, khiến cả 16 bài BackendIntegrationTest lỗi ở bước
khởi tạo chung. Chưa xác nhận bộ kiểm thử tích hợp PASS trên project mới.
