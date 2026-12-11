# Phân tích kiến trúc theo môn Kiến trúc phần mềm

Backend Spring Boot tổ chức theo kiểu Layered, xử lý đồng bộ từng request và lưu trạng thái nghiệp vụ trong PostgreSQL. Thiết kế ưu tiên tính đúng của dữ liệu khi nhiều sinh viên tranh chỗ và khả năng chịu tải lúc mở đăng ký. Phân tích đối chiếu mã nguồn tại commit `d7683e3` với các slide về kiểu kiến trúc, thuộc tính chất lượng, design pattern và ADD. [Sơ đồ tổng quan](diagrams/kien-truc.mmd)

## 1. Kiểu kiến trúc

| Kiểu trong slide | Cách áp dụng |
| --- | --- |
| Layered | API chuyển yêu cầu cho tầng nghiệp vụ. Adapter dữ liệu truy cập PostgreSQL qua các port mà tầng nghiệp vụ định nghĩa. |
| Request-based | Backend xử lý request đồng bộ. Client mang JWT trong mỗi request, còn PostgreSQL giữ dữ liệu nghiệp vụ. |
| Event-driven | Nhóm chọn trả kết quả đồng bộ theo D3. |
| Service-based | Backend là một JAR. Các module đăng nhập và đăng ký chạy trong cùng tiến trình. |
| Pipeline, Microkernel | Hệ thống hiện dùng các tầng nghiệp vụ và dữ liệu kể trên. |

`domain/port/` định nghĩa các giao diện như `SectionRepository`, `TransactionRunner` và `TokenGateway`. `BackendConfig` nối chúng với các lớp triển khai lúc khởi động. Cấu trúc này giảm phụ thuộc trực tiếp của nghiệp vụ vào hạ tầng và cho phép thay adapter khi kiểm thử. Khi triển khai qua Tailscale, API và nghiệp vụ chạy chung tiến trình, PostgreSQL chạy trên máy riêng và hai máy còn lại phát tải. [Quyết định thiết kế](open-decisions.md) · [Hướng dẫn triển khai](deploy-tailscale.md)

### Ba chỗ đề xuất chỉnh

1. **Lớp chuyển tiếp `RegistrationService`.** Các phương thức của instance chỉ gọi tiếp sang service chuyên trách. Cho controller phụ thuộc vào các service theo nhóm chức năng để bỏ bớt một bước chuyển tiếp.
2. **Chi tiết HTTP trong nghiệp vụ.** `Outcome` và `BusinessException` mang mã trạng thái HTTP. `EnrollmentService.sectionBody()` dựng cấu trúc phản hồi. Đề xuất trả kết quả và lỗi nghiệp vụ có kiểu rõ ràng, rồi ánh xạ sang status và DTO ở tầng API. Hợp đồng phát lại theo `Idempotency-Key` đòi hỏi lưu và trả lại đúng trạng thái cùng nội dung của phản hồi đã ghi.
3. **Phụ thuộc đo đạc từ API xuống dữ liệu.** `ApiSecurityFilter` import `data.metrics.QueryTimer` để ghi `dbMs`. Đặt giao diện đọc thời gian truy vấn ở thành phần đo đạc dùng chung, rồi nối lớp triển khai từ cấu hình. Bộ lọc vẫn ghi được `dbMs` mà chỉ cần biết giao diện đó.

## 2. Thuộc tính chất lượng và tactic

### Tính đúng dữ liệu

`EnrollmentService` và `IdempotencyService` xử lý đăng ký trong một giao dịch. Hệ thống khóa dòng tài khoản để tuần tự hóa các yêu cầu của cùng sinh viên. Sau khi nhận `Idempotency-Key`, hệ thống phát lại phản hồi đã lưu nếu hash SHA-256 của nội dung trùng khớp, hoặc trả 409 nếu nội dung khác. Các lớp được khóa theo ID tăng dần để giảm nguy cơ deadlock.

Sau khi có khóa, nghiệp vụ kiểm tra thời gian mở đợt, kỳ học, đăng ký trùng lớp hoặc môn, trùng ca và giới hạn tín chỉ. Lệnh tăng `enrolled_count` chỉ cập nhật khi lớp còn chỗ. Lỗi nghiệp vụ được rollback về savepoint và lưu lại để phát lại. Lỗi hạ tầng làm rollback giao dịch. PostgreSQL còn áp dụng `CHECK (enrolled_count BETWEEN 0 AND capacity)` và `UNIQUE (student_id, section_id)`. Sau mỗi phép đo, script kiểm bảy bất biến dữ liệu. [Luồng đăng ký](diagrams/luong-dang-ky.mmd) · [Truy vấn kiểm bất biến](../docker/verify/invariants.sql)

### Hiệu năng và chịu tải

| Tactic | Hiện thực |
| --- | --- |
| Quản lý tải đồng thời | `AdmissionController` cấp hạn mức riêng cho LOGIN, WRITE và READ. Khi nhóm hết chỗ, API trả 429. Cấu hình hiện đặt các giá trị `ADMIT_*` mặc định ở 0. |
| Giảm công việc trên đường xử lý | API dùng ETag/304 cho `GET /sections` và `GET /registration`. Tầng dữ liệu dùng Spring JDBC và phân trang theo cursor. PostgreSQL đặt `lock_timeout` 10 giây và `statement_timeout` 15 giây theo cấu hình mặc định. |
| Lưu bản sao dữ liệu đọc | `TtlCache` phục vụ hai endpoint GET kể trên với TTL mặc định 1 giây. Số chỗ trong cache phục vụ hiển thị. Giao dịch đăng ký kiểm tra và cấp chỗ trong PostgreSQL. |
| Điều chỉnh tài nguyên | Tomcat cho tối đa 20.000 kết nối và pool PostgreSQL có tối đa 20 kết nối theo mặc định. Triển khai hiện tại dùng một backend và một PostgreSQL. |

Ở tải đăng nhập riêng với B-off, CPU Java đạt khoảng 385% trên máy 4 vCPU, với thông lượng khoảng 26 lượt đăng nhập thành công mỗi giây. Chi phí bcrypt là nút thắt chính được ghi nhận ở tải này. [Cấu hình ứng dụng](../src/main/resources/application.yml) · [Kết quả B-login](B-login-overlap-report.md)

### Bảo mật

| Tactic | Hiện thực |
| --- | --- |
| Xác thực | bcrypt cost 10. Hệ thống dùng hash giả khi tài khoản không tồn tại để giảm chênh lệch thời gian phản hồi. `ApiSecurityFilter` kiểm JWT HS256 có thời hạn 60 phút. |
| Phân quyền | Route quản trị yêu cầu ADMIN. Route đăng ký yêu cầu STUDENT và dùng danh tính từ JWT khi truy cập lượt đăng ký. |
| Hạn chế truy cập | Tailscale giới hạn mạng triển khai. Chỉ máy API truy cập cổng DB. `/health` giới hạn theo IP. Tiến trình backend chạy dưới tài khoản container không có quyền root. |
| Bảo vệ đường truyền | Tailscale mã hóa lưu lượng giữa các máy triển khai. |
| Giới hạn tần suất | `MemoryRateLimiter` đếm request theo IP, tài khoản và mã đăng nhập. |
| Kiểm tra toàn vẹn | HMAC xác minh JWT. Hash nội dung giúp kiểm tra các lần sử dụng lại `Idempotency-Key`. |

Chi tiết về cấu hình và phạm vi bảo mật nằm trong [tài liệu bảo mật hệ thống](system-security.md).

### Các thuộc tính khác

- **Sẵn sàng.** `/api/v1/health` kiểm tra DB và container DB dùng `pg_isready`. API ánh xạ deadlock hoặc timeout DB sang 503. Log ghi `requestId`, `apiMs` và `dbMs`.
- **Dễ thay đổi và kiểm thử.** Các port cho phép kiểm thử nghiệp vụ với adapter giả. `Clock` được truyền vào service để đặt mốc thời gian trong test.
- **Triển khai.** Dockerfile nhiều giai đoạn đóng gói backend. CI chạy Maven test và kiểm tra nhanh trên Docker Compose. Script trong `docker/initdb` khởi tạo schema.
- **Tích hợp.** Hợp đồng API dùng REST/JSON, OpenAPI 3.1, mã HTTP, `ETag` và `Retry-After`.

## 3. Design pattern

| Pattern | Áp dụng trong hệ thống |
| --- | --- |
| Throttling | `AdmissionController` giới hạn số tác vụ đang xử lý. `MemoryRateLimiter` giới hạn tần suất ở server. Cả hai trả 429 kèm `Retry-After` khi từ chối request. |
| Bulkhead | LOGIN, WRITE và READ có hạn mức riêng. Ba nhóm vẫn dùng chung CPU và pool kết nối của backend. |
| Retry | Client k6 đọc `Retry-After`, thêm jitter rồi thử lại tối đa năm lần sau phản hồi 429. Với đăng ký, lần gửi lại giữ cùng `Idempotency-Key` và nội dung để server phát lại phản hồi đã lưu, nếu có. |
| Rate Limiting phía client | Preset B-rush chọn cửa sổ tăng tải theo mức danh nghĩa 12 VU login/s. Kịch bản overlap đặt cửa sổ 30 giây và các lần gửi lại vẫn có thể dồn tải. |
| Health Endpoint Monitoring | `/api/v1/health` kiểm tra kết nối DB. Endpoint hiện dùng chung cho kiểm tra sức khỏe ứng dụng. |
| Queue-Based Load Leveling, Priority Queue | D3 hoãn phương án hàng đợi. Phương án này cần đổi hợp đồng sang 202 và thêm cơ chế tra trạng thái. |
| API Gateway, Gatekeeper | `ApiSecurityFilter` thực hiện xác thực và chặn request trong tiến trình backend. Hệ thống hiện dùng bộ lọc này làm điểm kiểm tra chung. |
| Circuit Breaker, Ambassador, Sidecar, Valet Key | Triển khai hiện tại chưa dùng các pattern này. |
| Geode, CQRS, Sharding, Event Store | Hệ thống dùng một PostgreSQL cho nghiệp vụ đọc và ghi. Cache TTL phục vụ hiển thị từ cùng nguồn dữ liệu. |

## 4. Quy trình thiết kế

Pha 2 áp dụng vòng lặp ADD. Nhóm dùng yêu cầu của đề bài và mục tiêu 10.000 VU theo D6 để đề xuất các hướng như tăng giới hạn kết nối Tomcat (A), cache đọc và admission control (B). Các biến môi trường cho phép đổi cấu hình giữa những lần đo Kaggle. Nhóm đối chiếu thông lượng, độ trễ, tỷ lệ lỗi và kết quả kiểm bất biến sau mỗi lần chạy. [Phạm vi pha 2](phase-2-scope.md)

- **A.** Ở 10.000 VU, số request không phản hồi giảm từ 3.660 xuống 0 và `Enroll-201/s` giảm 15,5%. Giới hạn kết nối đã được đưa vào cấu hình mặc định. [Kết quả A](../load/results/2026-11-24-A/tables.md)
- **B.** Trong phép đo overlap, rush p95 giảm từ 60,6 giây, ở vùng timeout 60 giây của k6, xuống 0,389 giây. Với B-on, 52,4% VU chưa có token khi kết thúc. Kết quả này chưa đủ để chọn cấu hình B cho toàn luồng. [Kết quả B-login và B-overlap](B-login-overlap-report.md)

## 5. Rủi ro kiến trúc

- Backend và PostgreSQL đều là điểm lỗi đơn trong triển khai hiện tại.
- `MemoryRateLimiter` giữ bộ đếm theo tiến trình. Nếu triển khai nhiều backend, giới hạn chung đòi hỏi bộ đếm dùng chung.
- Các lần gửi lại 429 làm số request tăng. Ở B-login, bật B làm request/s tăng gần năm lần trong khi số lượt đăng nhập thành công mỗi giây giảm.
- JWT có giá trị đến khi hết hạn. Mạng riêng Tailscale đảm nhiệm mã hóa đường truyền của triển khai hiện tại.
