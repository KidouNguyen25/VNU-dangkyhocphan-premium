# Phân tích kiến trúc theo môn Kiến trúc phần mềm

Tài liệu đối chiếu hệ thống với các khái niệm trong slide môn Kiến trúc phần mềm: kiểu kiến trúc, thuộc tính chất lượng và tactic, design pattern, quy trình ADD. Mã nguồn đối chiếu tại commit `ec92576`. Sơ đồ tổng quan: [diagrams/kien-truc.mmd](diagrams/kien-truc.mmd).

## Tóm tắt

Hệ thống là một monolith theo kiểu Layered, xử lý đồng bộ theo từng request. Một backend Spring Boot và một PostgreSQL chạy trong mạng riêng Tailscale. Hai thuộc tính chất lượng được ưu tiên: dữ liệu đúng khi nhiều sinh viên đăng ký cùng lúc, và chịu được tải lúc mở đăng ký.

## 1. Kiểu kiến trúc

Slide `3-Kieu kien truc` trình bày 6 kiểu: Layered, Pipeline, Microkernel, Service-based, Event-driven, Request-based.

| Kiểu | Trong hệ thống |
| --- | --- |
| Layered | Kiểu chính: API (`api/`) → Nghiệp vụ (`domain/`) → Truy cập dữ liệu (`data/`) → PostgreSQL. Đề bài yêu cầu tầng nghiệp vụ không import web framework hay thư viện DB. |
| Request-based | Mỗi request được xử lý xong và trả kết quả ngay. Trạng thái nằm trong DB; dùng JWT nên server không giữ phiên. |
| Event-driven | Không dùng, theo quyết định [D3](open-decisions.md): xử lý đồng bộ, không hàng đợi, không trả 202. |
| Service-based | Không dùng: một file JAR, một DB. `auth/`, `enrollment/` là module trong cùng tiến trình. |
| Pipeline, Microkernel | Không dùng. |

Triển khai: ba lớp chạy chung một tiến trình trên máy backend; PostgreSQL ở máy riêng; thêm hai máy phát tải; cả bốn máy trong Tailscale. Cách đặt này khớp hướng dẫn trong slide `5-Designing Architecture`: lớp trình diễn gọi lớp nghiệp vụ đồng bộ thì đặt chung một máy.

Tầng nghiệp vụ không gọi thẳng tầng dữ liệu. `domain/port/` khai báo interface (`SectionRepository`, `TransactionRunner`, `TokenGateway`…), các lớp `data/*Impl` cài đặt chúng, `config/BackendConfig.java` nối lại lúc khởi động. Theo slide, đây là hai tactic Modifiability: giảm coupling bằng thành phần trung gian và binding muộn bằng đa hình.

Ba chỗ lệch so với Layered:

- Architecture sinkhole: slide cảnh báo khi từ 80% request đi qua một lớp chỉ để chuyển tiếp. Mọi method nghiệp vụ của `RegistrationService` chỉ gọi sang một service con.
- Tầng nghiệp vụ vẫn biết HTTP: `Outcome` và `BusinessException` mang mã 201/404/409/422; `EnrollmentService.sectionBody()` dựng sẵn JSON trả về.
- Lớp API chạm xuống tầng dữ liệu: `ApiSecurityFilter` dùng `data/metrics/QueryTimer`. Slide khuyên đặt phần dùng chung như log, đo đạc ở chỗ mọi lớp cùng truy cập được.

## 2. Thuộc tính chất lượng và tactic

Tactic theo slide `2-Quality Attributes`.

### Tính đúng dữ liệu

Tactic: ngăn ngừa lỗi bằng thiết kế. `POST /enrollments` chạy trong một giao dịch (`EnrollmentService.enroll`, `IdempotencyService.execute`):

1. Khóa dòng `account`; các request của cùng một sinh viên phải xếp hàng.
2. Ghi `Idempotency-Key`. Nếu khóa đã có: hash SHA-256 của body giống thì trả lại phản hồi cũ, khác thì trả 409.
3. Khóa các `section` theo id tăng dần (`FOR UPDATE`) để tránh deadlock, rồi kiểm lại đợt còn mở.
4. Kiểm sai kỳ, trùng lớp, trùng môn, trùng ca (bitmask 28 bit), vượt tín chỉ (`EnrollmentUtil`).
5. `UPDATE … SET enrolled_count = enrolled_count + 1 WHERE … AND enrolled_count < capacity`; không dòng nào được cập nhật nghĩa là lớp đầy.
6. Lỗi nghiệp vụ: rollback về savepoint và lưu phản hồi lỗi, gửi lại nhận đúng lỗi đó. Lỗi 5xx: rollback toàn bộ.

Lớp chặn cuối là ràng buộc DB: `CHECK (enrolled_count BETWEEN 0 AND capacity)` và `UNIQUE (student_id, section_id)`. Sau mỗi lần thử tải, [invariants.sql](../docker/verify/invariants.sql) kiểm 7 bất biến, ứng với tactic kiểm tra kết quả.

### Hiệu năng và chịu tải

| Tactic | Hiện thực |
| --- | --- |
| Quản lý yêu cầu | `AdmissionController`: mỗi nhóm LOGIN/WRITE/READ có số chỗ riêng, hết chỗ trả 429 ngay. Bật bằng `ADMIT_*`. |
| Giảm overhead | ETag/304 cho `GET /sections` và `GET /registration`; SQL viết tay qua Spring JDBC; phân trang bằng cursor; giao dịch ngắn (`lock_timeout` 10 s, `statement_timeout` 15 s). |
| Duy trì nhiều bản sao dữ liệu | `TtlCache` cho hai GET trên, bật bằng `READ_CACHE_TTL_MS`, mặc định tắt. Số chỗ trong cache chỉ để hiển thị; giao dịch DB mới quyết định cấp chỗ. |
| Tăng tài nguyên | Tomcat tối đa 20 000 kết nối; pool DB 20 kết nối. Chưa mở rộng ngang: một backend, một DB. |

Điểm nghẽn đo được là CPU Java, khoảng 350–385% trên 4 vCPU, chủ yếu do bcrypt khi đăng nhập (khoảng 26 lượt/s). Đây là đánh đổi giữa bảo mật và hiệu năng.

### Bảo mật

| Tactic | Hiện thực |
| --- | --- |
| Xác thực | bcrypt cost 10; tài khoản không tồn tại vẫn băm với hash giả để thời gian phản hồi không lộ tài khoản có thật. JWT HS256 sống 60 phút, kiểm ở `ApiSecurityFilter`. |
| Kiểm quyền | `/admin/**` cần ADMIN, `/enrollments/**` cần STUDENT. `studentId` lấy từ JWT nên không đụng được lượt đăng ký của người khác (404). |
| Hạn chế truy cập (vai trò như DMZ) | Mạng riêng Tailscale; cổng DB chỉ mở cho máy API; `/health` chỉ nhận IP trong danh sách cho phép; tài khoản DB quyền tối thiểu; container không chạy bằng root. |
| Mã hóa | Dựa vào mã hóa đường truyền của Tailscale; không có HTTPS riêng. |
| Phát hiện từ chối dịch vụ | `MemoryRateLimiter` đếm request mỗi phút theo IP, tài khoản và mã đăng nhập. |
| Kiểm tra toàn vẹn thông điệp | Chữ ký HMAC của JWT; hash body đi kèm `Idempotency-Key`. |

### Các thuộc tính khác

- Khả năng sẵn sàng: có phát hiện lỗi — `/api/v1/health` ping DB, healthcheck `pg_isready`, xử lý ngoại lệ tập trung; deadlock hoặc timeout của DB được đổi thành 503 kèm lời nhắn gửi lại; log mỗi request ghi `requestId`, `apiMs`, `dbMs`. Chưa có tactic phục hồi (dự phòng, chuyển đổi khi lỗi, sao lưu): backend và DB đều là điểm chết đơn.
- Khả năng thay đổi và kiểm thử: module nhỏ theo nhóm chức năng; interface ở `domain/port/` cho phép test nghiệp vụ không cần DB; `Clock` được tiêm vào để giả thời gian.
- Khả năng triển khai: Dockerfile nhiều giai đoạn; CI chạy test Maven, dựng Docker Compose và kiểm tra nhanh; script khởi tạo DB trong `docker/initdb`; biến môi trường làm feature flag. Chưa có CD, chưa có cách roll back schema.
- Khả năng tích hợp: theo chuẩn chung — REST/JSON, OpenAPI 3.1, mã HTTP chuẩn, `ETag`, `Retry-After`.

## 3. Design pattern

Slide phân biệt Throttling (server từ chối bớt request khi quá tải) với Rate Limiting (client tự giảm tốc độ gửi). Theo định nghĩa này, `MemoryRateLimiter` là Throttling. Slide cũng lấy đăng ký tín chỉ làm ví dụ cho Throttling.

| Mẫu | Trong hệ thống |
| --- | --- |
| Throttling | Có: `AdmissionController` và `MemoryRateLimiter` trả 429 kèm `Retry-After`. |
| Bulkhead | Một phần: đăng nhập (bcrypt nặng) không chiếm hết chỗ của đăng ký, nhưng ba nhóm vẫn chung CPU và pool kết nối. |
| Retry | Có: nhờ `Idempotency-Key`, gửi lại `POST /enrollments` là an toàn. Slide nhấn mạnh Retry chỉ an toàn với thao tác idempotent. |
| Rate Limiting | Chỉ ở client k6: 12 lượt đăng nhập/s; gặp 429 thì chờ theo `Retry-After`, thử lại tối đa 5 lần (`load/k6/auth.js`). |
| Health Endpoint Monitoring | Một phần: có `/health` nhưng chưa tách live/ready, chưa có bộ cân bằng tải gọi định kỳ. |
| Queue-Based Load Leveling, Priority Queue | Không: D3 hoãn vì phải đổi API sang trả 202 và thêm endpoint tra trạng thái. |
| API Gateway, Gatekeeper | Chưa có: `ApiSecurityFilter` làm việc tương tự nhưng chạy chung tiến trình với nghiệp vụ. |
| Circuit Breaker, Ambassador, Sidecar, Valet Key | Không cần: không gọi dịch vụ ngoài, không xử lý file lớn. |
| Geode, CQRS, Sharding, Event Store | Không: một trường, dữ liệu nhỏ. Cache chỉ để hiển thị là bước rất nhẹ theo hướng tách đọc/ghi của CQRS. |

## 4. Quy trình thiết kế

Pha 2 đi theo vòng lặp ADD trong slide `5-Designing Architecture`:

- Đầu vào: ràng buộc của đề bài và kịch bản 10 000 người dùng đồng thời (D6).
- Chọn hướng thiết kế: A (tăng kết nối Tomcat), cache đọc, B (admission control).
- Hiện thực: mỗi hướng bật/tắt bằng biến môi trường, giống architectural spike trong phương pháp của Microsoft.
- Phân tích: đo trước và sau trên Kaggle, rồi chạy kiểm bất biến.

Kết quả đến nay:

- A: ở 10 000 VU, số request không có phản hồi giảm từ 3 660 về 0, nhưng Enroll-201/s giảm 15% ([load/results/2026-11-24-A/](../load/results/2026-11-24-A/)). Cấu hình A đã thành mặc định trong `application.yml`.
- B: khi đăng nhập dồn vào lúc đăng ký, rush p95 giảm từ 60,6 s xuống 0,39 s; đổi lại 52% VU không đăng nhập được trong thời gian đo ([B-login-overlap-report.md](B-login-overlap-report.md)). Đây đúng là đánh đổi của Throttling. Nhóm chưa chốt; toggle mặc định vẫn là 0.

## 5. Rủi ro kiến trúc

- Một backend, một DB, chưa có tactic phục hồi.
- `MemoryRateLimiter` chỉ có hiệu lực trong một tiến trình. Chạy nhiều backend thì phải chuyển giới hạn ra chỗ dùng chung, ví dụ API Gateway.
- Client gửi lại khi gặp 429 làm tải tăng gấp bội. Ở B-login, req/s tăng gần 5 lần, phần lớn là 429 và lượt gửi lại.
- Không có HTTPS riêng; không thu hồi được JWT trước khi hết 60 phút.
