# Lịch sử thay đổi và kiểm thử hệ thống đăng ký học phần VNU

## Kết quả nổi bật trên Kaggle

### 1.000 VU · Đối chứng → Bản thử

| Thay đổi | p95 HTTP (ms) | p99 HTTP (ms) | ĐK/s | Kết quả bản thử | Phụ lục |
|---|---:|---:|---:|---|---|
| Đăng nhập trước giờ mở đăng ký | 1.283,93 → 841,02 | 1.986,75 → 1.201,03 | 136,37 → **223,07** | p95, p99 và ĐK/s đo trong giai đoạn đăng ký · **175,56 ĐK/s (+28,7%)** nếu tính cả 32,7 giây cấp JWT | [M4](#b4) |
| Chỉ tái sử dụng JWT | 12.344,06 → 3.900,68 | 14.035,93 → 7.709,71 | 24,24 → 116,85 | 0/3 lượt đạt | [M4](#b4) |
| Thêm cache đợt đăng ký khi đã tái sử dụng JWT | 1.408 → **1.247** | 3.995 → **3.686** | 192,76 → **202,67** | **↑ 5,1% ĐK/s** · Cả hai đạt 3/3 lượt · Trung bình 3 lượt | [M8](#b8) |
| Tái sử dụng JWT + 3 tối ưu DB + giới hạn BCrypt | 12.344,06 → 1.207,54 | 14.035,93 → 1.895,5 | 24,24 → **144,96** | **3/3 lượt đạt** · Lỗi 4,45% | [M4](#b4) |
| Giới hạn 4 lượt BCrypt đồng thời, chờ tối đa 30 giây | 790 → 700,5 | 1.155 → 982,5 | 217,94 → **225,71** | **4/4 lượt đạt** · Cả hai bản dùng cache xác minh và BCrypt cost 8 | [M5 · Vòng 4](#b5) |
| Dùng hàng đợi khi tranh chỗ | 2.757,03 → 501,62 | 3.879,09 → 823,55 | 49,16 → **30,19** | 0/3 lượt đạt · Khoảng 88% yêu cầu đăng ký nhận mã 429 | [M4](#b4) |

### 10.000 người dùng · Thời gian từ lần bấm đầu đến khi nhận JWT, chỉ tính đăng nhập thành công

| Cấu hình | p95 (s) | p99 (s) | Số người nhận JWT trung bình | Thời gian cấp đủ (s) | Lượt đạt | Phụ lục |
|---|---:|---:|---:|---:|---:|---|
| Tắt LoginGate | 57,35 | 59,48 | 1.839,5 | — | 0/2 | [M2 · S3](#b2) |
| LoginGate, 3 suất, có thử lại | 409,28 | 447,86 | 10.000 | 481 | 2/2 | [M2 · S3](#b2) |
| LoginGate, 4 suất, có thử lại | 342,17 | 376,14 | 10.000 | **406** | 2/2 | [M2 · S3](#b2) |

### 10.000 VU · D6 bắt buộc đăng nhập · Trung vị 3 lượt

| Bản | p95 HTTP (ms) | p99 HTTP (ms) | Yêu cầu ĐK đã gửi / mục tiêu | ĐK thành công | Lượt đạt | Phụ lục |
|---|---:|---:|---:|---:|---:|---|
| B0 · Gốc | 60.733,28 | 64.317,7 | 2/10.000 | 0 | **0/3** | [M7](#b7) |
| B2 · Pha 3 | 60.036,71 | 60.283,11 | 2/10.000 | 0 | **0/3** | [M7](#b7) |

## Mục lục

[Hướng dẫn dự án](../HUONG-DAN.md) · [Kiến trúc sau hợp nhất](kien-truc-cuoi-cung.md) · [Báo cáo JVM và BCrypt](phase-2-performance-duckysayhello.md)

[Kiến trúc baseline](#baseline) · [Lịch sử thay đổi](#changes) · [Phụ lục kiểm tải M0–M8](#bench)

<a id="baseline"></a>

## Baseline · Hệ thống trước khi tối ưu

### Kiến trúc hệ thống và luồng thử tải k6

Sơ đồ mô tả [backend tại `11bbb13`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/tree/11bbb1315b723996206f989d0fb04e265355f823/src/main/java/vn/edu/vnu/registration). Các số 1–5 là thứ tự gọi API của **một VU trong một vòng lặp** của [`full_scenario.js`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/11bbb1315b723996206f989d0fb04e265355f823/load/k6/full_scenario.js). Kịch bản này giống bản đo pha 1 tại `8ae5d7e`.

```mermaid
flowchart TB
    K6["k6 · full_scenario.js<br/>Mỗi VU chọn tài khoản từ accounts.json<br/>Đăng nhập lại ở đầu mỗi vòng"]
    subgraph API["Một tiến trình Spring Boot · cổng 8080"]
        F["Spring Security · ApiSecurityFilter<br/>Giới hạn theo IP và tài khoản<br/>Xác minh JWT khi có Bearer token"]
        C["ApiController<br/>Giới hạn đăng nhập theo mã tài khoản"]
        S["RegistrationService"]
        A["1. POST /auth/login<br/>AuthService<br/>Kiểm tra BCrypt và giờ đăng nhập<br/>Cấp JWT"]
        R["2. GET /registration<br/>RegistrationPeriodService<br/>3. GET /sections<br/>SectionService"]
        E["4. POST /enrollments<br/>5. DELETE /enrollments/{enrollmentId}<br/>EnrollmentService<br/>Khóa và cập nhật trong giao dịch"]
        J["Các repository dùng JdbcTemplate<br/>HikariCP · tối đa 20 kết nối mặc định"]
        F --> C --> S
        S --> A
        S --> R
        S --> E
        A --> J
        R --> J
        E --> J
    end
    DB[("PostgreSQL 16<br/>Tài khoản, đợt đăng ký, lớp học phần,<br/>lượt đăng ký và khóa chống xử lý trùng")]
    K6 -->|"HTTP /api/v1 · từng yêu cầu một"| F
    J -->|"SQL qua JDBC"| DB
    classDef client fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e
    classDef service fill:#ecfdf5,stroke:#047857,color:#064e3b
    classDef storage fill:#fef3c7,stroke:#b45309,color:#78350f
    class K6 client
    class A,R,E service
    class DB storage
```

- **Đăng nhập** — Nếu bước 1 không trả HTTP 200, VU chờ 1 giây rồi kết thúc vòng. Khi đăng nhập thành công, k6 gửi JWT trong các bước còn lại của vòng đó.
- **Chọn lớp** — k6 gọi `GET /sections?hasSeats=true&limit=10`, chọn ngẫu nhiên một lớp trong danh sách trả về và gửi đăng ký một lớp với `Idempotency-Key` mới. Nếu danh sách rỗng hoặc không đọc được phản hồi, k6 dùng ID lớp 1.
- **Hủy có điều kiện** — Chỉ khi bước 4 trả HTTP 201 và có `enrollmentId`, VU mới chờ 1 giây rồi gọi DELETE để trả chỗ. Với 409 hoặc 422, k6 bỏ qua bước hủy. VU nghỉ 1 giây cuối vòng trước khi đăng nhập lại.

### Backend có bao nhiêu service?

Cả hai mốc đều chạy **1 ứng dụng backend Spring Boot**. Một `ApiController` khai báo **10 API** dưới tiền tố `/api/v1`. Cách tổ chức mã bên trong thay đổi giữa hai mốc.

| Mốc | Số lớp Java có tên kết thúc bằng `Service` | Cách xử lý API |
|---|---:|---|
| Pha 1 · `8ae5d7e` | 1 | `RegistrationService` xử lý cả 10 API. |
|  |  |  |

### 10 API pha 1 · Tiền tố `/api/v1`

- **Tài khoản** — `POST /auth/login`, `GET /me`
- **Tra cứu** — `GET /registration`, `GET /sections`
- **Đăng ký học phần** — `GET /enrollments`, `POST /enrollments`, `DELETE /enrollments/{enrollmentId}`
- **Quản trị** — `PUT /admin/registration`, `PUT /admin/sections/{sectionId}`
- **Kiểm tra hệ thống** — `GET /health`

### API theo lớp xử lý tại `11bbb13`

Các lớp dưới đây chạy trong cùng một JVM. Cột cuối cho biết [kịch bản k6 toàn luồng](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/11bbb1315b723996206f989d0fb04e265355f823/load/k6/full_scenario.js) gọi **5 trong 10 API** theo thứ tự nào.

| API sau tiền tố `/api/v1` | Lớp xử lý sau `RegistrationService` | Chức năng | Quyền truy cập | Bước k6 |
|---|---|---|---|---|
| `POST /auth/login` | `AuthService` | Kiểm tra mật khẩu, giờ đăng nhập và cấp JWT | Không cần JWT | 1 |
| `GET /me` | `AuthService` | Xem thông tin tài khoản hiện tại | Đã đăng nhập | — |
| `GET /registration` | `RegistrationPeriodService` | Xem đợt đang mở và giờ máy chủ | Không cần JWT | 2 |
| `PUT /admin/registration` | `RegistrationPeriodService` | Tạo hoặc cập nhật đợt theo học kỳ | ADMIN | — |
| `GET /sections` | `SectionService` | Tìm và lọc lớp học phần | Không cần JWT | 3 |
| `PUT /admin/sections/{sectionId}` | `SectionService` | Tạo hoặc cập nhật lớp | ADMIN | — |
| `GET /enrollments` | `EnrollmentService` | Xem các lớp đã đăng ký của chính mình | STUDENT | — |
| `POST /enrollments` | `EnrollmentService` và `IdempotencyService` | Đăng ký 1–100 lớp trong một giao dịch, chống gửi trùng bằng `Idempotency-Key` | STUDENT | 4 |
| `DELETE /enrollments/{enrollmentId}` | `EnrollmentService` | Hủy lượt đăng ký của chính mình khi đợt còn mở | STUDENT | 5, nếu đăng ký thành công và có ID |
| `GET /health` | `RegistrationService.health()` gọi `RegistrationPeriodService.ping()` | Kiểm tra kết nối DB bằng `SELECT 1`, trả trạng thái và giờ máy chủ | IP được phép, không cần JWT | — |

`IdempotencyService` không có endpoint riêng. Hai API tra cứu ở bước 2 và 3 cho phép truy cập không cần JWT, dù k6 vẫn gửi token ở cả hai bước.

### Công nghệ và cấu hình tại mốc [`main` · `11bbb13`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/tree/11bbb1315b723996206f989d0fb04e265355f823)

| Thành phần | Cấu hình baseline |
|---|---|
| Backend | Java 17, Spring Boot 3.5.7, Spring MVC. Một ứng dụng REST xử lý đồng bộ đăng nhập, đăng ký và hủy học phần. |
| Cơ sở dữ liệu | PostgreSQL 16. HikariCP mặc định tối đa 20 kết nối, chờ lấy kết nối tối đa 5 giây. |
| Truy cập dữ liệu | Spring JDBC với `JdbcTemplate`, viết SQL trực tiếp và khóa hàng bằng `SELECT … FOR UPDATE`. Không dùng JPA hay Hibernate. |
| Xác thực | Spring Security, BCrypt cost 10, JWT HS256 có hạn 60 phút. Bộ giới hạn tốc độ lưu bộ đếm trong bộ nhớ từng tiến trình. |
| Cache | Backend không lưu đệm kết quả truy vấn. `GET /registration` và `GET /sections` vẫn đọc DB trước khi kiểm tra ETag. Nếu dữ liệu không đổi, API trả HTTP 304 để giảm dữ liệu truyền về. |
| Triển khai và mở rộng | Docker Compose mặc định chạy 1 container API và 1 container PostgreSQL. Chưa cấu hình cân bằng tải, nhiều bản API hay Kubernetes nên không có cơ chế tự tăng giảm số pod. |

Java 17 là phiên bản cấu hình trong Maven và Docker. [Bài thử tải pha 1 trên Kaggle][p1] chạy bản `8ae5d7e` bằng OpenJDK 21.0.12.

<a id="changes"></a>

## Lịch sử thay đổi mã nguồn và cấu trúc

Bảng ghi chi tiết **49 commit** của **To Huy**, **Khang Pham**, **KhoiTran05** và **duckysayhello**. 62 commit còn lại trên `main` được gộp thành **Baseline** để đối chiếu.

Ngày trong bảng theo ngày tác giả Git (giờ Việt Nam). Ngày chạy thử có thể khác ngày commit. Riêng ba commit đầu tiên của To Huy trên `feature/tohuy2710` được ghi chung vào ngày 20/11/2026 theo quy ước của báo cáo.

Cột cuối liên kết đến nhóm phép đo trên Kaggle. Dấu — nghĩa là chưa có phép đo Kaggle riêng cho thay đổi đó. Lịch sử gồm các thay đổi backend, kịch bản k6 và tài liệu của từng nhánh.

| Ngày | Thay đổi | Mô tả ngắn gọn | Người thay đổi | Bài đo |
|---|---|---|---|---|
| 25/10–07/11/2026 | **Baseline** · main | Từ một RegistrationService đến 6 lớp dịch vụ trong cùng ứng dụng. PostgreSQL 16, JDBC và 1 tiến trình API. | Baseline | [B0](#b0) |
| 15/11/2026 | **Chuẩn bị phiên đăng nhập**<br>`feature/tohuy2710`<br>`1361b29` | Lấy token trước khi bắt đầu đo tải đăng ký. | To Huy | [M1](#b1) |
| 20/11/2026 | **Loại tệp Kaggle cục bộ**<br>`feature/tohuy2710`<br>`4f39be4` | Thêm quy tắc bỏ qua tệp cấu hình Kaggle trong Git. | To Huy | — |
| 20/11/2026 | **Trả kết quả ngay khi ghi**<br>`feature/tohuy2710`<br>`892664d` | Dùng `UPDATE … RETURNING` để lấy nội dung phản hồi đã lưu, bỏ bước đọc lại. | To Huy | [M4](#b4) |
| 20/11/2026 | **Rút ngắn thời gian giữ khóa lớp**<br>`feature/tohuy2710`<br>`84aac40` | Đọc danh sách đã đăng ký sau khi khóa tài khoản và trước khi khóa các lớp. | To Huy | [M4](#b4) |
| 21/11/2026 | **Tự động hóa notebook Kaggle**<br>`feature/huy`<br>[`7e277c7`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/7e277c72fcce7197d0acea1b9bc0ac0f20c4bd70) | Thêm công cụ đóng gói mã nguồn, tạo notebook và điều phối lượt thử tải. | To Huy | [M1](#b1) |
| 21/11/2026 | **Dùng lại JWT trong k6**<br>`feature/khangpham`<br>[`7d91c62`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/7d91c6280fa6213499e3131a51fe4b6459d9fc1b) | Mỗi VU giữ token riêng, làm mới trước hạn, xóa khi gặp 401 và chờ trước khi thử lại. | Khang Pham | [M4](#b4) · [M8](#b8) |
| 22/11/2026 | **Tách tải đăng nhập và đăng ký**<br>`feature/tohuy2710`<br>`d07c30d` | Chạy hai tiến trình để phân biệt chi phí đăng nhập với xử lý nghiệp vụ. | To Huy | [M1](#b1) |
| 22/11/2026 | **Đo chi phí BCrypt**<br>`feature/khoitlm`<br>[`c524bd7`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/c524bd7dfaf46b067d890cbedee3cebafe437eef) | Đo thời gian xác minh mật khẩu với cost 8, 10, 12 và nhiều mức đồng thời. | KhoiTran05 | [M2](#b2) |
| 24/11/2026 | **Truy vấn lịch sử đăng ký**<br>`feature/tohuy2710`<br>`1beb1c3` | Tạo lịch sử học tập và thử chỉ đọc các trường cần kiểm tra nghiệp vụ. | To Huy | [M1](#b1) |
| 24/11/2026 | **Tập hợp thử nghiệm của Huy**<br>`feature/huy`<br>[`eaed477`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/eaed47775a69a768d7141a4117a45109f6b3a2a1) | Đưa tối ưu khóa, ghi trả kết quả, đăng nhập trước, tách tải và truy vấn lịch sử vào feature/huy. | To Huy | [M1](#b1) |
| 24/11/2026 | **Sức chứa đăng nhập S2**<br>`feature/khoitlm`<br>[`1b3cb4d`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/1b3cb4d815f12b80cb0d135e6491f2f27b61d1dd) | Phát số yêu cầu cố định mỗi giây, mỗi người chỉ thử một lần. | KhoiTran05 | [M2](#b2) |
| 26/11/2026 | **Giới hạn đăng nhập bằng LoginGate**<br>`feature/khoitlm`<br>[`85a6847`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/85a68471a8a2f972f9729f930b7262277ad5e45b) | Giới hạn số lượt xử lý đồng thời và số người chờ, chờ tối đa 2 giây. | KhoiTran05 | [M2](#b2) |
| 26/11/2026 | **Giới hạn riêng bước BCrypt**<br>`feature/khangpham`<br>[`b27d900`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/b27d9009c7702f3c4fd1ade2286db1230aaf248a) | Dùng hai semaphore, mặc định 8 lượt chạy và 16 lượt chờ. Quá 200 ms trả 503 BCRYPT_BUSY. | Khang Pham | [M4](#b4) |
| 27/11/2026 | **Kiểm thử LoginGate**<br>`feature/khoitlm`<br>[`72a3939`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/72a393971a32a1e977d3913a2020ab9521d35016) | Kiểm tra hàng chờ, hết hạn, trả suất và giới hạn đồng thời. | KhoiTran05 | [M2](#b2) |
| 29/11/2026 | **Bảo vệ POST /auth/login**<br>`feature/khoitlm`<br>[`141a172`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/141a1722e24dc6484d1d5be97249c399b5a13195) | Đặt cổng trước hạn mức tài khoản. Khi đầy trả 503 LOGIN_BUSY kèm Retry-After. | KhoiTran05 | [M2](#b2) |
| 30/11/2026 | **Đặc tả lỗi quá tải**<br>`feature/khoitlm`<br>[`24af60f`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/24af60fa8583dcecfd27285178bc7d753af0d061) | Bổ sung LOGIN_BUSY và Retry-After vào tài liệu API và OpenAPI. | KhoiTran05 | [M2](#b2) |
| 01/12/2026 | **Nguyên mẫu hàng đợi đăng ký**<br>`feature/tohuy2710`<br>`04c94f2` | Thử nhận yêu cầu bằng HTTP 202 và cho phép truy vấn kết quả sau. | To Huy | [M1](#b1) |
| 02/12/2026 | **Hẹn thời gian thử lại**<br>`feature/khoitlm`<br>[`5650d2c`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/5650d2c0aca46fb37cf5f5af6ff1b5a8645f10f9) | Phân bố Retry-After trong 1–60 giây theo năng lực xử lý gần nhất. | KhoiTran05 | [M2](#b2) |
| 03/12/2026 | **Kiểm thử JWT và BCrypt**<br>`feature/khangpham`<br>[`bae60bc`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/bae60bc148fe27f970aac22bfb4f2b06fea0cf69) | Bổ sung kiểm thử phiên k6 và giới hạn xác minh mật khẩu. | Khang Pham | [M4](#b4) |
| 04/12/2026 | **Chạy thử trên Windows**<br>`feature/duckysayhello`<br>[`e14dc83`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/e14dc8354f9153983efcb97397fcd47acbe7664c) | Tự dựng Docker, nạp dữ liệu, sửa script đồng thời và đo luồng đăng ký với một lần đăng nhập mỗi VU. | duckysayhello | [M3](#b3) |
| 04/12/2026 | **Đăng nhập dồn tải S3**<br>`feature/khoitlm`<br>[`00a04c1`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/00a04c12d03955ebb1c55a8a207051836bec9194) | Cho từng sinh viên thử lại theo Retry-After đến khi có JWT hoặc hết giờ. | KhoiTran05 | [M2](#b2) |
| 05/12/2026 | **Thử API bất đồng bộ**<br>`feature/huy`<br>[`49b8bfc`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/49b8bfc49d4d5438412946c3ba220fb9ddfa93e1) | Đưa biến thể hàng đợi đăng ký vào bộ thử nghiệm của feature/huy. | To Huy | [M1](#b1) |
| 06/12/2026 | **Đo hàng đợi bằng k6**<br>`feature/huy`<br>[`8445aa3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/8445aa3d88d1bab724a37b9e0250d5eac0140b6d) | Theo dõi yêu cầu từ lúc gửi đến khi nhận kết quả cuối cùng. | To Huy | [M1](#b1) |
| 06/12/2026 | **Cache lượt đọc và xử lý cạn kết nối**<br>`feature/duckysayhello`<br>[`b57d1e3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/b57d1e349540c0f32e230b46cc9a0d6ce92f8cac) | Cache lớp và đợt đăng ký, xóa khi quản trị cập nhật. Trả 503 khi hết kết nối DB. | duckysayhello | [M3](#b3) |
| 06/12/2026 | **Bộ đo đăng nhập**<br>`feature/khoitlm`<br>[`1eebc79`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/1eebc7928bafa5b7b025e10f3c405d3711fbb986) | Tự dựng hai bản, chạy JFR và S1–S3 đổi thứ tự, tổng hợp bảng và biểu đồ. | KhoiTran05 | [M2](#b2) |
| 07/12/2026 | **Đo hàng đợi trên nhánh cũ**<br>`feature/tohuy2710`<br>`8d6562f` | Thêm kịch bản k6 tương ứng với bản 8445aa3 trên feature/huy. | To Huy | [M1](#b1) |
| 08/12/2026 | **Notebook so sánh LoginGate**<br>`feature/khoitlm`<br>[`b365fb2`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/b365fb25c37ad961b065c1a91f687f7e31319239) | Chạy đối chứng trước và sau trên cùng máy Kaggle. | KhoiTran05 | [M2](#b2) |
| 10/12/2026 | **Hướng dẫn chạy S1–S3**<br>`feature/khoitlm`<br>[`4f8ffdd`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/4f8ffddbce2066c039d94ef6b0ee180daa15e97a) | Ghi cách dùng bộ đo đăng nhập pha 2. | KhoiTran05 | [M2](#b2) |
| 10/12/2026 | **Tăng kết nối Tomcat**<br>`feature/duckysayhello`<br>[`b11b8f4`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/b11b8f4afde6806320784938e8ed3f93fcf8592c) | Tăng trần lên 20.000 kết nối và hàng chờ lên 2.048, đo với 10.000 VU. | duckysayhello | [M3](#b3) |
| 10/12/2026 | **Bộ chạy thử nghiệm tích hợp**<br>`feature/huy`<br>[`626916c`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/626916c295998a4cc8f06d737dacf80ce3890e62) | Chọn biến thể, thu thập số đăng ký thành công, từ chối và kiểm tra bất biến. | To Huy | [M1](#b1) · [M6](#b6) |
| 11/12/2026 | **Đồng bộ bộ chạy trên nhánh cũ**<br>`feature/tohuy2710`<br>`1b28d1e` | Tích hợp các biến thể trên feature/tohuy2710. | To Huy | [M1](#b1) |
| 11/12/2026 | **Báo cáo tải 10.000 VU**<br>`feature/duckysayhello`<br>[`55918c7`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/55918c73bebbb909cf4418a793526703aab880c3) | Chạy enroll_only với 10.000 tài khoản, tăng tải trong 250 giây. | duckysayhello | [M3](#b3) |
| 11/12/2026 | **Báo cáo đối chứng pha 1**<br>`feature/duckysayhello`<br>[`383a270`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/383a2709f42989189f66c94b0f632efc0fbdef63) | Chạy lại full_scenario với 1.000 VU, đăng nhập mỗi vòng. | duckysayhello | [M3](#b3) |
| 11/12/2026 | **Xác minh JWT và giới hạn BCrypt**<br>`feature/khangpham`<br>[`a302198`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/a3021983dc343e43ad9259e0795e4071b6e06fd3) | Ghi kết quả kiểm thử Node, Java và hướng dẫn cấu hình. | Khang Pham | [M4](#b4) |
| 11/12/2026 | **Sửa cách đếm sức chứa**<br>`feature/khoitlm`<br>[`8e72080`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/8e7208022a52e40159ec7e14fa93bfb68d635494) | Khởi tạo đủ VU và chỉ đếm HTTP 200 hoàn tất trong khoảng phát tải. | KhoiTran05 | [M2](#b2) |
| 12/12/2026 | **Kiểm thử chức năng LoginGate**<br>`feature/khoitlm`<br>[`98b49bc`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/98b49bca27c0ead4a35bd0a28c6b80a72af3b10b) | Tổng hợp kiểm thử, biểu đồ và dữ liệu S1–S3 cho LoginGate. | KhoiTran05 | [M2](#b2) |
| 13/12/2026 | **Ma trận Huy và Khang**<br>`codex/huy-khang-benchmark`<br>`fa8bf2c` `a33d793` | Gộp hai hướng thử nghiệm, tạo 18 cấu hình từ 6 yếu tố về SQL, tách tải, BCrypt và JWT. | To Huy | [M4](#b4) |
| 15/12/2026 | **Gộp SQL đăng ký và hủy**<br>`feature/duckysayhello`<br>[`4af3ab7`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/4af3ab7d0a56afb1e0e3e9c440d741b4923675b8) | Dùng một câu SQL cho mỗi thao tác, đo riêng ở 1.000 VU. | duckysayhello | [M5](#b5) |
| 15/12/2026 | **Giới hạn đồng thời khi đăng nhập**<br>`feature/duckysayhello`<br>[`4af3ab7`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/4af3ab7d0a56afb1e0e3e9c440d741b4923675b8) [`5df3c70`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/5df3c700a99e8d1f098a2a693b1b526f9ba017eb) | Thử giới hạn BCrypt và điều chỉnh số luồng Tomcat, thời gian chờ kết nối DB. | duckysayhello | [M5](#b5) |
| 15/12/2026 | **Cache xác minh mật khẩu**<br>`feature/duckysayhello`<br>[`5df3c70`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/5df3c700a99e8d1f098a2a693b1b526f9ba017eb) [`0347826`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/03478264890ca65f62fef940e4440b44418122bb) | Thử nhớ kết quả xác minh đúng trong 10 phút khi đăng nhập lặp lại. Mặc định tắt. | duckysayhello | [M5](#b5) |
| 15/12/2026 | **Thử BCrypt cost 8**<br>`feature/duckysayhello`<br>[`5df3c70`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/5df3c700a99e8d1f098a2a693b1b526f9ba017eb) [`0347826`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/03478264890ca65f62fef940e4440b44418122bb) | Đo với dữ liệu mẫu băm ở cost 8 thay cho 10. Cấu hình mặc định vẫn là 10. | duckysayhello | [M5](#b5) |
| 15/12/2026 | **Bộ đo JVM vòng 3**<br>`feature/duckysayhello`<br>[`8b3b659`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/8b3b65968b427174db8ba9d843b5af3ae16ef517) | Thử ParallelGC, luồng ảo, giảm log và giảm pool DB còn 10 kết nối. | duckysayhello | [M5](#b5) |
| 16/12/2026 | **Đổi cơ chế khóa**<br>`feature/duckysayhello`<br>[`497e59a`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/497e59a031ecb503f61db221f9851d0ec76ab7d7) | Thay synchronized bằng ReentrantLock trong cache và bộ giới hạn tốc độ để tránh ghim luồng trên Java 21. | duckysayhello | [M5](#b5) |
| 17/12/2026 | **Hàng đợi BCrypt vòng 4**<br>`feature/duckysayhello`<br>[`9120974`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/9120974a769a4981d680a76b04a2369fd5c2f7b9) | Thử 4 suất BCrypt, chờ tối đa 30 giây kết hợp cache xác minh, cost 8 và ParallelGC. | duckysayhello | [M5](#b5) |
| 18/12/2026 | **Cache đợt đăng ký khi đăng nhập**<br>`feature/khangpham`<br>[`724bb32`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/724bb32a0c1daa18a353dd4edf591d1902a8f241) | Caffeine lưu kết quả 1 giây khi bật, xóa sau cập nhật thành công. Các nghiệp vụ khác vẫn đọc DB. | Khang Pham | [M8](#b8) |
| 19/12/2026 | **Đối chứng JWT và cache đợt đăng ký**<br>`feature/khangpham`<br>[`2aa73b1`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/2aa73b1c85c63d17fc4e3f4a72171841b347a1f9) | Lưu notebook Kaggle so sánh bốn cấu hình, mỗi cấu hình chạy ba lượt tại 1.000 VU. | Khang Pham | [M8](#b8) |
| 20/12/2026 | **Ghi theo nhóm khi đăng ký nhiều lớp**<br>`feature/huy`<br>[`3f5cdf3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/3f5cdf3ccf0b26fb0dd6f407ca7a0d3f32be6070) | Với 5 lớp, gộp 10 lệnh ghi thành 2, giữ rollback và thứ tự kết quả. | To Huy | [M7](#b7) · 5 lớp/đơn |
| 20/12/2026 | **Kiểm tra lịch và đọc dữ liệu**<br>`feature/huy`<br>[`3f5cdf3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/3f5cdf3ccf0b26fb0dd6f407ca7a0d3f32be6070) | Dùng tập hợp và bitmask để dò trùng. Thử đọc 4 trường thay cho toàn bộ bản ghi. | To Huy | — |
| 20/12/2026 | **So sánh JDBC, JPA và cache**<br>`feature/huy`<br>[`3f5cdf3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/3f5cdf3ccf0b26fb0dd6f407ca7a0d3f32be6070) | Thêm profile đo JPA và thử cache trang lớp. Backend chính tiếp tục dùng JDBC. | To Huy | — |
| 20/12/2026 | **Giới hạn đăng nhập có thể bật tắt**<br>`feature/huy`<br>[`3f5cdf3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/3f5cdf3ccf0b26fb0dd6f407ca7a0d3f32be6070) | Thêm bộ giới hạn theo JVM, trả 503 và Retry-After khi đầy. | To Huy | — |
| 20/12/2026 | **Giảm chi phí ghi log**<br>`feature/huy`<br>[`3f5cdf3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/3f5cdf3ccf0b26fb0dd6f407ca7a0d3f32be6070) | Lấy mẫu 1% thay cho 100%, vẫn ghi yêu cầu chậm và một số mã lỗi. Tách chế độ đo SQL. | To Huy | — |
| 20/12/2026 | **Thử nhiều bản API sau Nginx**<br>`feature/huy`<br>[`3f5cdf3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/3f5cdf3ccf0b26fb0dd6f407ca7a0d3f32be6070) | Dùng Redis chia sẻ hạn mức, giữ tổng cộng 18 kết nối DB cho 1–3 bản API. | To Huy | — |
| 20/12/2026 | **Giám sát và bảo trì dữ liệu**<br>`feature/huy`<br>[`3f5cdf3`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/3f5cdf3ccf0b26fb0dd6f407ca7a0d3f32be6070) | Thêm Flyway, tác vụ dọn dữ liệu chống xử lý trùng, Prometheus và Grafana. | To Huy | — |
| 21/12/2026 | **So sánh hàng đợi với ghi đồng bộ**<br>`feature/huy`<br>[`6020231`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/60202317fed7ce0d69c53fe63999a4b5d7559ce7) | Thêm bộ đo so sánh ghi đồng bộ và hàng đợi khi tranh một chỗ. | To Huy | [M4](#b4) · bài tương tự |
| 21/12/2026 | **Kịch bản tải pha 3**<br>`feature/huy`<br>[`6020231`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/60202317fed7ce0d69c53fe63999a4b5d7559ce7) | Thêm kịch bản pha 3 với 5 tình huống tải 10.000 VU. | To Huy | [M7](#b7) |
| 22/12/2026 | **Cập nhật API và báo cáo pha 2–3**<br>`feature/huy`<br>[`9fe68ff`](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/commit/9fe68ff879322b1e69da641dfe5170cd9e43a094) | Đồng bộ OpenAPI, tài liệu vận hành và kết quả đối chứng. Ghi rõ khác biệt giữa B2 đã đo và bản cuối. | To Huy | [M6](#b6) · [M7](#b7) |

<a id="bench"></a>

## Phụ lục · Kết quả kiểm tải trên Kaggle

[M0 · Baseline](#b0) · [M1 · Bốn thử nghiệm độc lập](#b1) · [M2 · LoginGate](#b2) · [M3 · Cache và Tomcat](#b3) · [M4 · Huy–Khang](#b4) · [M5 · JVM và BCrypt](#b5) · [M6 · Pha 2](#b6) · [M7 · Pha 3](#b7) · [M8 · JWT và cache đợt đăng ký](#b8)

Mỗi dòng ứng với một cấu hình và một mức tải. **VU** là số người dùng ảo. **req/s** đếm mọi yêu cầu HTTP, **ĐK/s** chỉ đếm lượt đăng ký thành công. Độ trễ tính bằng **ms**. p95 và p99 mặc định tính trên HTTP, trừ khi tiêu đề ghi rõ thao tác.

**Số lượt đạt** ghi số lượt đạt trên tổng số lượt chạy. 0/3 là cả ba lượt đều trượt. Dấu — nghĩa là thiếu số đo hoặc bài thử không chấm tiêu chí đó. Lỗi nghiệp vụ 409/422 được tách khỏi lỗi kỹ thuật theo từng kịch bản. Tỷ lệ lỗi hiển thị có thể đã làm tròn.

Ở mức D6, bài thử còn yêu cầu đủ 50.000 yêu cầu HTTP và 10.000 lần gửi đăng ký. Đạt 7/7 kiểm tra SQL chỉ xác nhận tính nhất quán dữ liệu.

Nguồn gồm báo cáo trong Git và các phiên Codex lưu trên máy. Khi có nhiều lượt, bảng dùng trung vị từng chỉ số, trừ nhóm ghi rõ cách tính khác. Chỉ đối chiếu trong cùng kịch bản và điều kiện chạy.

<a id="b0"></a>

### M0. Baseline · Đăng nhập lại mỗi vòng · p95 < 3.000 ms, p99 < 5.000 ms, lỗi < 10%

[Bản 8ae5d7e, ngày 29/10][p1]. Cả 11 lượt trên Kaggle đều đạt 7/7 bất biến. Mức cao nhất đạt cả ba tiêu chí là 100 VU.

| VU | Môi trường | p95 | p99 | req/s | Lỗi (%) | Kết quả |
|---|---|---|---|---|---|---|
| 50 | Kaggle | 137 | 228 | 86,6 | — | Đạt |
| 100 | Kaggle | 1.795 | 2.331 | 115,3 | — | Đạt |
| 150 | Kaggle | 3.194 | 4.020 | 124,2 | — | Trượt |
| 200 | Kaggle | 4.120 | 5.238 | 130,9 | — | Trượt |
| 250 | Kaggle | 5.363 | 6.928 | 136,7 | — | Trượt |
| 300 | Kaggle | 5.853 | 7.752 | 130,3 | — | Trượt |
| 350 | Kaggle | 6.391 | 8.365 | 138,3 | — | Trượt |
| 400 | Kaggle | 6.707 | 8.681 | 140,3 | — | Trượt |
| 450 | Kaggle | 7.216 | 9.290 | 139,8 | — | Trượt |
| 500 | Kaggle | 7.775 | 9.744 | 137,0 | — | Trượt |
| 1.000 | Kaggle | 13.417,5 | 16.289,1 | 114,6 | 0,03 | Trượt |

<a id="b1"></a>

### M1. To Huy · Bốn thử nghiệm độc lập · p95 < 3.000 ms, p99 < 5.000 ms, lỗi < 10%

Kaggle, 1.000 VU. Mỗi thay đổi có đối chứng riêng. Cột cuối là mức cao nhất đạt cả ba tiêu chí trong đợt quét 50–500 VU, tách biệt với lượt chính 1.000 VU. 88/88 lượt đạt 7/7 kiểm tra SQL.

Ở dòng **Bật**, ↓ chỉ mức giảm p95, p99 và tỷ lệ lỗi so với **Đối chứng** cùng thử nghiệm. ↑ chỉ mức tăng thông lượng và số VU đạt.

| Thử nghiệm | Cấu hình | p95 | p99 | p95 ĐK | req/s | ĐK/s | Lỗi (%) | Kết quả tại 1.000 VU | VU đạt khi quét |
|---|---|---|---|---|---|---|---|---|---|
| Đăng nhập trước | Đối chứng | 13.802,5 | 15.435,4 | 9.679,4 | 117,6 | 23,15 | 0 | Trượt | 100 |
| Đăng nhập trước | Bật | 1.088<br>(↓ 92,1%) | 1.512<br>(↓ 90,2%) | 1.140,2<br>(↓ 88,2%) | 768,5<br>(↑ 553,5%) | 192,12<br>(↑ 729,9%) | 0 | Đạt | 500<br>(↑ 400,0%) |
| Tách tiến trình | Đối chứng | 15.354,4 | 17.082,9 | 11.720,5 | 94,4 | 17,94 | 0,02 | Trượt | 100 |
| Tách tiến trình | Bật | 51.470,1 | 56.450,2 | 49,6<br>(↓ 99,6%) | 77,1 | 15,44 | 0,08 | Trượt | 50 |
| Đọc gọn | Đối chứng | 19.014,4 | 21.175,6 | 13.134,7 | 95,1 | 18,39 | 0,03 | Trượt | 100 |
| Đọc gọn | Bật | 17.580,2<br>(↓ 7,5%) | 21.789,2 | 13.435,3 | 99,2<br>(↑ 4,3%) | 19,34<br>(↑ 5,2%) | 0,04 | Trượt | 100 |
| Hàng đợi | Đối chứng | 13.056,8 | 15.313,9 | 11.635,75 | 108,1 | 11,23 | 1,2 | Trượt | 250 |
| Hàng đợi | Bật | 13.796,5 | 16.318,6 | 12.975,75 | 115,8<br>(↑ 7,1%) | 0,28 | 21,01 | Trượt | 100 |

Cấp 1.000 JWT trước lượt đo mất 33,8 s. Khi chia đều 4 CPU cho hai tiến trình, p95 đăng nhập tăng từ 17.036 lên 56.447 ms. Truy vấn mẫu rút từ 0,318 xuống 0,244 ms. Với hàng đợi, 2.717/3.128 yêu cầu nhận 429, chỉ 34 đăng ký thành công so với 1.359 khi ghi đồng bộ.

**Cách đọc phần trăm ở M2–M7** — ↓ chỉ mức giảm p95, p99, lỗi, lượt bị từ chối, bỏ qua hoặc chưa nhận JWT. ↑ chỉ mức tăng thông lượng và số lượt thành công. Không tính phần trăm khi thiếu đối chứng hoặc giá trị đối chứng bằng 0.

M2 so với cổng tắt, M3 so với cache tắt cùng mức tải và số thứ tự lượt chạy. M4 so với cấu hình tắt 6 thay đổi hoặc đối chứng riêng của từng bài bổ sung. M5 và M6 so với bản gốc cùng vòng hoặc mức tải. M7 so với B0 cùng kịch bản và số VU.

<a id="b2"></a>

### M2. KhoiTran05 · LoginGate

[Kaggle 4 vCPU, 10–11/12][gate]. Trung bình 2 lượt, đảo thứ tự bản chạy. P là số suất đồng thời. BCrypt cost 10 mất 124,6 ms/lần trên Kaggle.

#### S1 · Đăng nhập mỗi vòng

Lỗi là tổng lỗi kỹ thuật qua 2 lượt, tách riêng phản hồi LOGIN_BUSY. Chỉ số p95 và p99 HTTP tính cả các phản hồi từ chối nhanh. Cả 16 lượt đạt kiểm tra dữ liệu.

| VU | Cổng | p95 | p99 | p95 login thành công | p95 ĐK | req/s | ĐK/s | LOGIN_BUSY/s | Lỗi (lượt) |
|---|---|---|---|---|---|---|---|---|---|
| 100 | Tắt | 2.303 | 2.708 | 2.708 | 197 | 97,4 | 19,5 | 0 | 0 |
| 100 | P=3 | 1.667,5<br>(↓ 27,6%) | 1.780,5<br>(↓ 34,3%) | 1.790,5<br>(↓ 33,9%) | 22<br>(↓ 88,8%) | 104,2<br>(↑ 7,0%) | 17,6 | 16,07 | 0 |
| 300 | Tắt | 8.059,5 | 9.973,5 | 9.973,5 | 1.687,5 | 113,2 | 22,65 | 0,004 | 0 |
| 300 | P=3 | 1.634<br>(↓ 79,7%) | 1.740<br>(↓ 82,6%) | 1.789,5<br>(↓ 82,1%) | 18<br>(↓ 98,9%) | 252,85<br>(↑ 123,4%) | 19,1 | 158,03 | 0 |
| 500 | Tắt | 9.951,5 | 12.570,5 | 12.557,5 | 3.986 | 116,55 | 23,25 | 0,017 | 2 |
| 500 | P=3 | 24<br>(↓ 99,8%) | 1.813,5<br>(↓ 85,6%) | 1.869,5<br>(↓ 85,1%) | 21,5<br>(↓ 99,5%) | 399,9<br>(↑ 243,1%) | 18,7 | 307,92 | 0<br>(↓ 100,0%) |
| 1.000 | Tắt | 15.920 | 20.028,5 | 19.950,5 | 10.670 | 112,8 | 22,05 | 0,054 | 18 |
| 1.000 | P=3 | 33,5<br>(↓ 99,8%) | 1.993,5<br>(↓ 90,0%) | 2.144,5<br>(↓ 89,3%) | 30<br>(↓ 99,7%) | 759,65<br>(↑ 573,4%) | 17,05 | 680,08 | 0<br>(↓ 100,0%) |

#### S2 · Chỉ đăng nhập, không thử lại

Tải đặt là số yêu cầu dự kiến mỗi giây trong 60 giây. p95 và p99 chỉ tính đăng nhập thành công. Lượt bị k6 bỏ qua không vào mẫu số phản hồi. Đăng nhập OK/s chỉ tính HTTP 200 hoàn tất trong 60 giây phát tải theo bản phân tích lại.

| Tải đặt (req/s) | Cổng | p95 | p99 | Đăng nhập OK/s | Bận (%) | Lỗi khác (%) | Lượt bỏ qua |
|---|---|---|---|---|---|---|---|
| 20 | Tắt | 155,5 | 168,5 | 19,8 | 0 | 0 | 0 |
| 20 | P=2 | 2.067,5 | 2.085 | 15,4 | 19,7 | 0 | 0 |
| 20 | P=3 | 155<br>(↓ 0,3%) | 167,5<br>(↓ 0,6%) | 19,9<br>(↑ 0,5%) | 0 | 0 | 0 |
| 20 | P=4 | 153,5<br>(↓ 1,3%) | 163<br>(↓ 3,3%) | 19,8 | 0 | 0 | 0 |
| 40 | Tắt | 16.393,5 | 17.349,5 | 24,1 | 0 | 0 | 487,5 |
| 40 | P=2 | 2.090<br>(↓ 87,3%) | 2.115<br>(↓ 87,8%) | 15,4 | 59,9 | 0 | 0<br>(↓ 100,0%) |
| 40 | P=3 | 1.597<br>(↓ 90,3%) | 1.616,5<br>(↓ 90,7%) | 20,8 | 46,1 | 0 | 0<br>(↓ 100,0%) |
| 40 | P=4 | 1.447<br>(↓ 91,2%) | 1.521,5<br>(↓ 91,2%) | 24,9<br>(↑ 3,3%) | 36 | 0 | 0<br>(↓ 100,0%) |
| 60 | Tắt | 30.061,5 | 31.026,5 | 24,2 | 0 | 0 | 1.301 |
| 60 | P=2 | 2.108<br>(↓ 93,0%) | 2.121,5<br>(↓ 93,2%) | 15,3 | 73,45 | 0 | 0<br>(↓ 100,0%) |
| 60 | P=3 | 1.623,5<br>(↓ 94,6%) | 1.673,5<br>(↓ 94,6%) | 20,7 | 64,25 | 0 | 0<br>(↓ 100,0%) |
| 60 | P=4 | 1.470<br>(↓ 95,1%) | 1.530,5<br>(↓ 95,1%) | 24,8<br>(↑ 2,5%) | 57,4 | 0 | 0<br>(↓ 100,0%) |
| 80 | Tắt | 38.625 | 39.637 | 24,3 | 0 | 0 | 2.253 |
| 80 | P=2 | 2.110<br>(↓ 94,5%) | 2.126,5<br>(↓ 94,6%) | 15,3 | 80,1 | 0 | 0<br>(↓ 100,0%) |
| 80 | P=3 | 1.623,5<br>(↓ 95,8%) | 1.681<br>(↓ 95,8%) | 20,8 | 73,15 | 0 | 0<br>(↓ 100,0%) |
| 80 | P=4 | 1.447,5<br>(↓ 96,3%) | 1.513<br>(↓ 96,2%) | 25,1<br>(↑ 3,3%) | 67,8 | 0 | 0<br>(↓ 100,0%) |
| 100 | Tắt | 47.603 | 48.537 | 24,3 | 0 | 0 | 3.192,5 |
| 100 | P=2 | 2.112,5<br>(↓ 95,6%) | 2.125,5<br>(↓ 95,6%) | 15,3 | 84,15 | 0 | 0<br>(↓ 100,0%) |
| 100 | P=3 | 1.631<br>(↓ 96,6%) | 1.666,5<br>(↓ 96,6%) | 20,7 | 78,6 | 0 | 0<br>(↓ 100,0%) |
| 100 | P=4 | 1.463<br>(↓ 96,9%) | 1.538<br>(↓ 96,8%) | 24,9<br>(↑ 2,5%) | 74,4 | 0 | 0<br>(↓ 100,0%) |

#### S3 · 10.000 sinh viên đăng nhập trong 100 giây, cần cấp đủ 10.000 JWT trong 600 giây

Hạn 600 giây. Các phân vị tính từ lần bấm đầu đến lúc nhận JWT, chỉ gồm người đăng nhập thành công.

| Cổng | Nhận JWT | Chưa nhận | p95 (s) | p99 (s) | Cấp đủ (s) | Số lượt đạt |
|---|---|---|---|---|---|---|
| Tắt | 1.839,5 | 8.160,5 | 57,35 | 59,48 | — | 0/2 |
| P=3 | 10.000<br>(↑ 443,6%) | 0<br>(↓ 100,0%) | 409,28 | 447,86 | 481 | 2/2 |
| P=3, thử lại sau 1 s | 6.281<br>(↑ 241,5%) | 3.719<br>(↓ 54,4%) | 595,74 | 600,45 | — | 0/2 |
| P=4 | 10.000<br>(↑ 443,6%) | 0<br>(↓ 100,0%) | 342,17 | 376,14 | 406 | 2/2 |

<a id="b3"></a>

### M3. duckysayhello · Cache, Tomcat và kịch bản pha 1 · p95 < 3.000 ms, p99 < 5.000 ms, lỗi < 10%

[Số đo Kaggle][base]. Kịch bản enroll_only đăng nhập một lần, sau đó lặp xem lớp, đăng ký và hủy. Độ trễ của riêng bước đăng ký khác độ trễ của cả luồng.

#### Kaggle · Quét tải theo cấu hình

Kịch bản pha 1 đo HTTP toàn hệ thống. Các lượt quét cache và Tomcat đo sau bước đăng nhập. Cột cuối lấy kết quả kiểm tra đã lưu trong từng tệp sweep.csv.

| Kịch bản | VU | p95 | p99 | p95 ĐK | req/s | Lỗi (%) | Kết quả |
|---|---|---|---|---|---|---|---|
| Pha 1 trên bản mới | 50 | 128 | 179 | 20 | 87,3 | 0 | Đạt |
| Pha 1 trên bản mới | 100 | 1.569 | 2.051 | 172 | 120,5 | 0 | Đạt |
| Pha 1 trên bản mới | 150 | 3.127 | 3.851 | 435 | 127,1 | 0 | Trượt |
| Pha 1 trên bản mới | 200 | 4.018 | 5.168 | 748 | 136 | 0 | Trượt |
| Pha 1 trên bản mới | 250 | 5.182 | 6.652 | 1.238 | 138,7 | 0 | Trượt |
| Pha 1 trên bản mới | 300 | 5.902 | 7.849 | 1.731 | 143,2 | 0 | Trượt |
| Pha 1 trên bản mới | 350 | 6.226 | 8.123 | 2.204 | 142,1 | 0,02 | Trượt |
| Pha 1 trên bản mới | 400 | 6.511 | 8.454 | 2.556 | 144 | 0 | Trượt |
| Pha 1 trên bản mới | 450 | 7.016 | 9.048 | 3.309 | 144,1 | 0 | Trượt |
| Pha 1 trên bản mới | 500 | 7.311 | 9.114 | 3.568 | 143,6 | 0,01 | Trượt |
| Cache tắt | 250 | 13 | 20 | 16 | 279,1 | 0 | 3/3 |
| Cache tắt | 500 | 89 | 288 | 105 | 541,6 | 0 | 3/3 |
| Cache tắt | 1.000 | 1.278 | 4.104 | 1.262 | 609,9 | 0,01 | 3/3 |
| Cache 1 s | 250 | 12<br>(↓ 7,7%) | 18<br>(↓ 10,0%) | 14<br>(↓ 12,5%) | 279,6<br>(↑ 0,2%) | 0 | 3/3 |
| Cache 1 s | 500 | 68<br>(↓ 23,6%) | 334 | 115 | 543,6<br>(↑ 0,4%) | 0 | 3/3 |
| Cache 1 s | 1.000 | 959<br>(↓ 25,0%) | 3.798<br>(↓ 7,5%) | 1.057<br>(↓ 16,2%) | 635,3<br>(↑ 4,2%) | 0<br>(↓ 100,0%) | 2/3 |
| Tomcat 20.000 | 2.500 | 7.764 | 19.310 | 7.294 | 544,5 | 0 | Trượt |
| Tomcat 20.000 | 5.000 | 19.979 | 28.376 | 18.825 | 496,1 | 0 | Trượt |
| Tomcat 20.000 | 10.000 | 56.492 | 62.325 | 54.270 | 402,9 | 3,62 | Trượt |

#### Kaggle · Lượt chính có bước đăng nhập

Với kịch bản pha 1, p95 và p99 tính trên toàn hệ thống. Với `enroll_only`, hai chỉ số này chỉ tính cho luồng xem lớp, đăng ký và hủy. Cột req/s tính toàn bộ HTTP.

| Cấu hình | VU | p95 | p99 | p95 login | req/s | Lỗi (%) | Kết quả |
|---|---|---|---|---|---|---|---|
| Pha 1 trên bản mới | 1.000 | 12.576,7 | 15.298,5 | 15.266,1 | 121,8 | 0 | Trượt |
| Cache tắt · lần 1 | 1.000 | 2.920,1 | 7.119,1 | 11.650,2 | 444,5 | 0 | Trượt |
| Cache tắt · lần 2 | 1.000 | 3.267,1 | 8.947,1 | 14.056,1 | 402,1 | 0 | Trượt |
| Cache tắt · lần 3 | 1.000 | 5.246,9 | 9.301,5 | 13.819,8 | 323,5 | 0 | Trượt |
| Cache 1 s · lần 1 | 1.000 | 2.859<br>(↓ 2,1%) | 6.784,3<br>(↓ 4,7%) | 11.235,1<br>(↓ 3,6%) | 489,6<br>(↑ 10,1%) | 0 | Trượt |
| Cache 1 s · lần 2 | 1.000 | 3.203,3<br>(↓ 2,0%) | 12.071,8 | 17.285 | 398,9 | 0 | Trượt |
| Cache 1 s · lần 3 | 1.000 | 3.673,9<br>(↓ 30,0%) | 8.256,9<br>(↓ 11,2%) | 13.211,4<br>(↓ 4,4%) | 395,5<br>(↑ 22,3%) | 0 | Trượt |
| Tomcat 20.000 | 10.000 | 60.544,3 | 88.262,7 | 76.121,8 | 184,4 | 24,54 | Trượt |

<a id="b4"></a>

### M4. To Huy và Khang Pham · 1.000 VU · p95 < 3.000 ms, p99 < 5.000 ms, lỗi < 10%

Kaggle 4 vCPU, 3 lượt mỗi cấu hình chính. Bảng chỉ hiển thị các cấu hình có số liệu chi tiết ở 1.000 VU.

| Cấu hình | p95 | p99 | ĐK/s | Lỗi (%) | Số lượt đạt |
|---|---|---|---|---|---|
| Pha 1 chạy lại | 13.324,24 | 15.162,61 | 24,03 | 0,02 | 0/3 |
| Tắt 6 thay đổi | 12.344,06 | 14.035,93 | 24,24 | 0,01 | 0/3 |
| Chỉ JWT | 3.900,68<br>(↓ 68,4%) | 7.709,71<br>(↓ 45,1%) | 116,85<br>(↑ 382,1%) | 0<br>(↓ 100,0%) | 0/3 |
| Chỉ giới hạn BCrypt | 545,12<br>(↓ 95,6%) | 677,44<br>(↓ 95,2%) | 23,75 | 41,59 | 0/3 |
| Chỉ tách tiến trình | 47.146,47 | 52.583 | 15,9 | 0,04 | 0/3 |
| DB + JWT | 3.961,44<br>(↓ 67,9%) | 8.038,15<br>(↓ 42,7%) | 117,97<br>(↑ 386,7%) | 0<br>(↓ 100,0%) | 0/3 |
| 3 tối ưu DB + JWT + giới hạn BCrypt | 1.207,54<br>(↓ 90,2%) | 1.895,5<br>(↓ 86,5%) | 144,96<br>(↑ 498,0%) | 4,45 | 3/3 |
| DB + JWT + tách tiến trình | 2.261,31<br>(↓ 81,7%) | 13.906,13<br>(↓ 0,9%) | 138,38<br>(↑ 470,9%) | 0,04 | 0/3 |
| DB + giới hạn BCrypt + tách tiến trình | 670,85<br>(↓ 94,6%) | 825,61<br>(↓ 94,1%) | 16,1 | 49,46 | 0/3 |
| Cả 6 thay đổi | 1.256,16<br>(↓ 89,8%) | 1.986,94<br>(↓ 85,8%) | 122,71<br>(↑ 406,2%) | 5,84 | 3/3 |

#### Tác động lên số đăng ký thành công mỗi giây ở 1.000 VU

Trung vị chênh lệch theo cặp qua 3 lần lặp. Ba dòng đầu là ba tối ưu DB. Số âm nghĩa là giảm thông lượng.

| Yếu tố | Bật riêng (Δ ĐK/s) | Giữ trong bản ghép đủ 6 (Δ ĐK/s) |
|---|---|---|
| Đọc trước khi khóa | 0,15 | -0,33 |
| UPDATE … RETURNING | 0,04 | 3,88 |
| Đọc ít cột | -0,01 | 5,41 |
| Tách tiến trình | -8,53 | -18,35 |
| Giới hạn BCrypt | -0,49 | -14,08 |
| Tái sử dụng JWT | 95,75 | 106,52 |

#### Hai đối chứng bổ sung ở 1.000 VU

| Kịch bản | p95 | p99 | p95 đến kết quả ĐK | ĐK/s | Lỗi (%) | Số lượt đạt |
|---|---|---|---|---|---|---|
| Đăng nhập khi vào bài | 1.283,93 | 1.986,75 | 1.327,75 | 136,37 | 5 | 3/3 |
| Cấp JWT trước | 841,02<br>(↓ 34,5%) | 1.201,03<br>(↓ 39,5%) | 876<br>(↓ 34,0%) | 223,07<br>(↑ 63,6%) | 0<br>(↓ 100,0%) | 3/3 |
| Tranh chỗ · đồng bộ | 2.757,03 | 3.879,09 | 2.575 | 49,16 | 3,51 | 2/3 |
| Tranh chỗ · hàng đợi | 501,62<br>(↓ 81,8%) | 823,55<br>(↓ 78,8%) | 2.801,95 | 30,19 | 30,11 | 0/3 |

Tính cả 32,7 s cấp JWT, đăng nhập trước đạt 175,56 ĐK/s. Hàng đợi trả 429 cho khoảng 88% yêu cầu đăng ký. Tỷ lệ này dùng mẫu số khác tỷ lệ lỗi HTTP.

<a id="b5"></a>

### M5. duckysayhello · Đo riêng từng thay đổi · p95 < 3.000 ms, p99 < 5.000 ms, lỗi < 10%

[Bốn vòng trên Kaggle][perf], mỗi vòng dùng 1.000 VU và đăng nhập lại mỗi lần lặp. So sánh với dòng gốc trong cùng vòng. Số lượt đạt dựa trên mã thoát k6 đã lưu. Tỷ lệ lỗi tính từ phản hồi HTTP và có thể làm tròn về 0%.

#### Vòng 1

Gốc là cấu hình mặc định. L giới hạn 4 lượt BCrypt, không chờ. Q dùng 100 luồng Tomcat và chờ DB tối đa 2 s. C cache 3 s. S gộp SQL đăng ký và hủy.

| Bật thêm | VU | p95 | p99 | p95 ĐK | req/s | ĐK/s | Lỗi (%) | Số lượt đạt |
|---|---|---|---|---|---|---|---|---|
| Gốc | 1.000 | 12.925 | 16.559 | 10.211 | 128,5 | 25,51 | 0,03 | 0/3 |
| C | 1.000 | 12.221<br>(↓ 5,4%) | 14.226<br>(↓ 14,1%) | 9.472<br>(↓ 7,2%) | 129,4<br>(↑ 0,7%) | 25,5 | 0,01<br>(↓ 66,7%) | 0/3 |
| L | 1.000 | 39<br>(↓ 99,7%) | 206<br>(↓ 98,8%) | 45<br>(↓ 99,6%) | 784,4<br>(↑ 510,4%) | 19,02 | 87,87 | 0/3 |
| Q | 1.000 | 11.404<br>(↓ 11,8%) | 13.370<br>(↓ 19,3%) | 9.500<br>(↓ 7,0%) | 129,6<br>(↑ 0,9%) | 25,69<br>(↑ 0,7%) | 0<br>(↓ 100,0%) | 0/3 |
| S | 1.000 | 12.639<br>(↓ 2,2%) | 15.229<br>(↓ 8,0%) | 9.537<br>(↓ 6,6%) | 129,6<br>(↑ 0,9%) | 25,55<br>(↑ 0,2%) | 0<br>(↓ 100,0%) | 0/3 |
| C + L + Q | 1.000 | 32<br>(↓ 99,8%) | 206<br>(↓ 98,8%) | 44<br>(↓ 99,6%) | 785,8<br>(↑ 511,5%) | 19,17 | 87,81 | 0/3 |
| C + L + S | 1.000 | 41<br>(↓ 99,7%) | 207<br>(↓ 98,7%) | 47<br>(↓ 99,5%) | 784<br>(↑ 510,1%) | 18,98 | 87,9 | 0/3 |
| C + Q + S | 1.000 | 11.642<br>(↓ 9,9%) | 13.684<br>(↓ 17,4%) | 9.876<br>(↓ 3,3%) | 130,6<br>(↑ 1,6%) | 25,8<br>(↑ 1,1%) | 0<br>(↓ 100,0%) | 0/3 |
| L + Q + S | 1.000 | 34<br>(↓ 99,7%) | 207<br>(↓ 98,7%) | 46<br>(↓ 99,5%) | 785,3<br>(↑ 511,1%) | 18,93 | 87,95 | 0/3 |
| C + L + Q + S | 1.000 | 35<br>(↓ 99,7%) | 207<br>(↓ 98,7%) | 46<br>(↓ 99,5%) | 784,9<br>(↑ 510,8%) | 18,62 | 88,14 | 0/3 |

#### Vòng 2

Gốc gồm Q, C, S. V cache xác minh 10 phút. B dùng BCrypt cost 8. W dùng 4 suất BCrypt, chờ tối đa 30 s và 1.200 luồng Tomcat.

| Bật thêm | VU | p95 | p99 | p95 ĐK | req/s | ĐK/s | Lỗi (%) | Số lượt đạt |
|---|---|---|---|---|---|---|---|---|
| Gốc | 1.000 | 13.118 | 14.782 | 10.634 | 123,1 | 24,09 | 0 | 0/3 |
| B | 1.000 | 3.316<br>(↓ 74,7%) | 3.993<br>(↓ 73,0%) | 2.900<br>(↓ 72,7%) | 341,7<br>(↑ 177,6%) | 68,05<br>(↑ 182,5%) | 0 | 0/3 |
| V | 1.000 | 2.807<br>(↓ 78,6%) | 7.550<br>(↓ 48,9%) | 2.228<br>(↓ 79,0%) | 624,3<br>(↑ 407,1%) | 124,86<br>(↑ 418,3%) | 0 | 0/3 |
| W | 1.000 | 29.932 | 30.127 | 38<br>(↓ 99,6%) | 115,4 | 22,64 | 2,1 | 0/3 |
| B + V | 1.000 | 1.225<br>(↓ 90,7%) | 1.598<br>(↓ 89,2%) | 1.322<br>(↓ 87,6%) | 871,9<br>(↑ 608,3%) | 174,36<br>(↑ 623,8%) | 0 | 3/3 |
| B + W | 1.000 | 9.857<br>(↓ 24,9%) | 12.042<br>(↓ 18,5%) | 47<br>(↓ 99,6%) | 365,2<br>(↑ 196,7%) | 73,05<br>(↑ 203,2%) | 0 | 0/3 |
| V + W | 1.000 | 1.594<br>(↓ 87,8%) | 30.011 | 1.679<br>(↓ 84,2%) | 673,2<br>(↑ 446,9%) | 126,43<br>(↑ 424,8%) | 1,69 | 0/3 |
| B + V + W | 1.000 | 1.952<br>(↓ 85,1%) | 2.587<br>(↓ 82,5%) | 2.018<br>(↓ 81,0%) | 875,2<br>(↑ 611,0%) | 131,45<br>(↑ 445,7%) | 1,98 | 0/3 |

#### Vòng 3

Gốc thêm V và B vào Q, C, S. J dùng ParallelGC và heap 2 GiB cố định. T bật luồng ảo. G giảm log. P giảm pool DB xuống 10.

| Bật thêm | VU | p95 | p99 | p95 ĐK | req/s | ĐK/s | Lỗi (%) | Số lượt đạt |
|---|---|---|---|---|---|---|---|---|
| Gốc | 1.000 | 1.211 | 1.676 | 1.284 | 867,5 | 173,49 | 0 | 3/3 |
| G | 1.000 | 1.239 | 1.676 | 1.344 | 864,4 | 172,23 | 0 | 3/3 |
| J | 1.000 | 1.077<br>(↓ 11,1%) | 1.462<br>(↓ 12,8%) | 1.178<br>(↓ 8,3%) | 940,4<br>(↑ 8,4%) | 188,07<br>(↑ 8,4%) | 0 | 3/3 |
| P | 1.000 | 1.201<br>(↓ 0,8%) | 1.599<br>(↓ 4,6%) | 1.268<br>(↓ 1,2%) | 857,1 | 171,42 | 0 | 1/3 |
| T | 1.000 | 60.001 | 60.001 | 60.001 | 53,1 | 5,51 | 29,13 | 0/3 |
| G + J + P | 1.000 | 1.008<br>(↓ 16,8%) | 1.475<br>(↓ 12,0%) | 1.090<br>(↓ 15,1%) | 937,6<br>(↑ 8,1%) | 187,45<br>(↑ 8,0%) | 0 | 1/3 |
| G + J + T | 1.000 | 52.662 | 60.000 | 54.252 | 55,5 | 5,42 | 43,67 | 0/3 |
| G + P + T | 1.000 | 20.035 | 35.702 | 15.128 | 183,5 | 14,55 | 36,51 | 0/3 |
| J + P + T | 1.000 | 35.284 | 43.169 | 22.761 | 101,4 | 8,75 | 37,86 | 0/3 |
| G + J + P + T | 1.000 | 51.422 | 51.563 | 51.091 | 45,5 | 4,78 | 37,78 | 0/3 |

#### Vòng 4

Gốc dùng khóa ReentrantLock và thêm J vào cấu hình gốc vòng 3. T bật luồng ảo. W giới hạn BCrypt ở 4 suất, chờ tối đa 30 s và giữ 100 luồng Tomcat.

| Bật thêm | VU | p95 | p99 | p95 ĐK | req/s | ĐK/s | Lỗi (%) | Số lượt đạt |
|---|---|---|---|---|---|---|---|---|
| Gốc | 1.000 | 790 | 1.155 | 877 | 1.090,05 | 217,94 | 0 | 4/4 |
| T | 1.000 | 1.109,5 | 2.007 | 1.323 | 1.096,7<br>(↑ 0,6%) | 195 | 0,645 | 0/4 |
| W | 1.000 | 700,5<br>(↓ 11,3%) | 982,5<br>(↓ 14,9%) | 738,5<br>(↓ 15,8%) | 1.130,1<br>(↑ 3,7%) | 225,71<br>(↑ 3,6%) | 0 | 4/4 |
| T + W | 1.000 | 1.115 | 1.966,5 | 1.268 | 1.084,7 | 199,01 | 0,6 | 0/4 |

<a id="b6"></a>

### M6. To Huy · Pha 2 · p95 < 3.000 ms, p99 < 5.000 ms, lỗi < 1%

M6 dùng [đối chứng riêng](../load/results/phase2/manifest.json) trên nền `626916c`. [Bản thử](../load/results/phase2/kaggle-candidate.csv) được so với [bản gốc](../load/results/phase2/kaggle-control.csv) cùng mức tải. [Bản thử pha 2][h2] gộp nhiều thay đổi nên chưa thể kết luận về hiệu quả của từng thay đổi.

- Gộp cập nhật sĩ số và thêm đăng ký thành hai lệnh SQL cho đơn nhiều lớp.
- Đo thời gian truy vấn JDBC và xuất số liệu qua Prometheus.

#### Toàn luồng · Từ 5.000 VU · Một lần đăng nhập mỗi VU

Mỗi đơn chỉ có một lớp nên kịch bản không kích hoạt ghi theo nhóm. Cả 12 lượt đều giữ đủ 7/7 bất biến nhưng không đạt ngưỡng hiệu năng.

- **5.000 VU** · Trung vị ĐK/s của cả hai bản đều bằng 0. Mỗi bản chỉ có đăng ký thành công ở lượt đầu.
- **10.000 VU** · Mọi yêu cầu đều thất bại khi đăng nhập.

| Môi trường | Bản | VU | p95 | p99 | p95 login | p95 ĐK | req/s | ĐK/s | Lỗi (%) | Số lượt đạt |
|---|---|---|---|---|---|---|---|---|---|---|
| Kaggle | Gốc | 5.000 | 60.707,02 | 61.228,65 | 60.778,01 | — | 47,2 | 0 | 86,18 | 0/3 |
| Kaggle | Thử | 5.000 | 60.175,05<br>(↓ 0,9%) | 60.551,14<br>(↓ 1,1%) | 60.175,05<br>(↓ 1,0%) | — | 56,11<br>(↑ 18,9%) | 0 | 100 | 0/3 |
| Kaggle | Gốc | 10.000 | 62.676 | 72.846,11 | 62.676 | — | 75,19 | 0 | 100 | 0/3 |
| Kaggle | Thử | 10.000 | 59.439,15<br>(↓ 5,2%) | 59.956,91<br>(↓ 17,7%) | 59.439,15<br>(↓ 5,2%) | — | 113,3<br>(↑ 50,7%) | 0 | 100 | 0/3 |

<a id="b7"></a>

### M7. To Huy · Pha 3 · p95 < 3.000 ms, p99 < 5.000 ms, lỗi < 1%

[Báo cáo pha 3][h3] và [48 lượt Kaggle](../load/results/phase3/trials.json). B0 là 626916c, B1 là bản sau pha 2, B2 là bản pha 3 ở chế độ minimal trước lần sửa cuối. Cả 48 lượt đạt 7/7 bất biến. Bản cuối chưa chạy lại toàn bộ 48 lượt trên Kaggle.

#### Kaggle · Toàn luồng

Mỗi người đăng nhập một lần. Số lỗi là tổng của 3 lượt, tỷ lệ lỗi là trung vị. Ở 1.000 VU cả ba bản trượt p99. B2 chưa đạt mục tiêu riêng 1.000 req/s, p95 HTTP dưới 600 ms, p95 login dưới 3.000 ms và p95 ĐK dưới 500 ms.

| VU | Bản | p95 | p99 | p95 login | p95 ĐK | req/s | Lỗi (%) | Tổng lỗi | Số lượt đạt |
|---|---|---|---|---|---|---|---|---|---|
| 500 | B0 | 590,06 | 1.727,65 | 5.201,89 | 623,75 | 585,43 | 0 | 0 | 3/3 |
| 500 | B1 | 729,84 | 1.892,73 | 5.308,14 | 760 | 560,51 | 0 | 0 | 3/3 |
| 500 | B2 | 604,78 | 1.719,02<br>(↓ 0,5%) | 5.249,59 | 661 | 585,85<br>(↑ 0,1%) | 0,001 | 2 | 3/3 |
| 1.000 | B0 | 936,98 | 7.300,93 | 14.246,61 | 746,9 | 823,65 | 0 | 0 | 0/3 |
| 1.000 | B1 | 1.010,2 | 7.416,52 | 14.925,45 | 770,85 | 773,46 | 0 | 0 | 0/3 |
| 1.000 | B2 | 856,28<br>(↓ 8,6%) | 7.286,32<br>(↓ 0,2%) | 15.171,1 | 702<br>(↓ 6,0%) | 818,15 | 0 | 0 | 0/3 |

#### Kaggle · 10.000 VU, mỗi người một vòng

Mỗi bài yêu cầu đủ 10.000 vòng và 10.000 lần gửi đăng ký. Bài có sẵn JWT và D6 còn yêu cầu đủ 50.000 HTTP. Số lượt đạt dựa trên mã thoát k6 từng lần. Dấu — ở độ trễ chỉ trường hợp không có đủ mẫu.

| Kịch bản | Bản | p95 | p99 | req/s | HTTP | Gửi ĐK | ĐK thành công | Lỗi (%) | Số lượt đạt |
|---|---|---|---|---|---|---|---|---|---|
| Có sẵn JWT | B0 | 11.776,07 | 13.887,89 | 467,96 | 49.632 | 9.816 | 5.348 | 7,38 | 0/3 |
| Có sẵn JWT | B2 | 13.008,56 | 13.793,03<br>(↓ 0,7%) | 451,02 | 49.392 | 9.696 | 5.674<br>(↑ 6,1%) | 7,73 | 0/3 |
| 80% có JWT | B0 | 20.056,45 | 20.649,93 | 399,48 | 43.768 | 8.437 | 4.472 | 4,72 | 0/3 |
| 80% có JWT | B2 | 17.694,95<br>(↓ 11,8%) | 19.540,87<br>(↓ 5,4%) | 358,64 | 44.196<br>(↑ 1,0%) | 8.318 | 4.080 | 6,04 | 0/3 |
| 1 lớp, 100 chỗ | B0 | 18.897,03 | 56.626,5 | 154,94 | 10.000 | 10.000 | 100 | 17,07 | 0/3 |
| 1 lớp, 100 chỗ | B2 | 21.115,97 | 56.484,42<br>(↓ 0,3%) | 155,72<br>(↑ 0,5%) | 10.000 | 10.000 | 100 | 17,07 | 0/3 |
| 500 lớp, 5 lớp/đơn | B0 | 18.708,45 | 49.204,51 | 158,92 | 10.000 | 10.000 | 8.293 | 17,07 | 0/3 |
| 500 lớp, 5 lớp/đơn | B2 | 16.790,13<br>(↓ 10,3%) | 49.673,4 | 149,55 | 10.000 | 10.000 | 8.307<br>(↑ 0,2%) | 16,93<br>(↓ 0,8%) | 0/3 |
| D6 bắt buộc login | B0 | 60.733,28 | 64.317,7 | 66,69 | 12.802 | 2 | 0 | 88,09 | 0/3 |
| D6 bắt buộc login | B2 | 60.036,71<br>(↓ 1,1%) | 60.283,11<br>(↓ 6,3%) | 70,14<br>(↑ 5,2%) | 12.694 | 2 | 0 | 89,07 | 0/3 |

<a id="b8"></a>

### M8. Khang Pham · Tái sử dụng JWT và cache đợt đăng ký · 1.000 VU

| Thiết lập | Chi tiết |
|---|---|
| Nguồn | [Notebook Kaggle · Trung bình 3 lượt mỗi cấu hình](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/2aa73b1c85c63d17fc4e3f4a72171841b347a1f9/load/notebooks/vnu-login-three-repeats.ipynb) · [Cấu hình trên nhánh feature/khangpham](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/2aa73b1c85c63d17fc4e3f4a72171841b347a1f9/docs/phase-2-auth.md) |
| JWT | Baseline và Cache-only đăng nhập mỗi vòng · JWT-only và JWT + Cache dùng lại JWT của từng VU |
| Cache | Caffeine lưu thông tin đợt đăng ký trong 1 giây cho bước đăng nhập · Xóa cache trong JVM sau khi cập nhật đợt thành công |
| [Dữ liệu lưu trong cache](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/2aa73b1c85c63d17fc4e3f4a72171841b347a1f9/src/main/java/vn/edu/vnu/registration/domain/auth/model/RegistrationPeriod.java) | Học kỳ, giờ mở đăng nhập, giờ mở đăng ký, giờ đóng đăng ký, trạng thái đợt đăng ký và giới hạn tín chỉ |
| QC pha 1 | p95 HTTP < 3.000 ms · p99 HTTP < 5.000 ms · Lỗi HTTP < 10% |

| Chỉ số | Baseline | JWT-only | Cache-only | JWT + Cache |
|---|---:|---:|---:|---:|
| HTTP p95 (ms) | 12.456 | 1.408 | 13.201 | **1.247** |
| HTTP p99 (ms) | 15.527 | 3.995 | 17.497 | **3.686** |
| Login p95 thành công (ms) | 15.456 | 7.909 | 17.466 | **7.511** |
| HTTP req/s | 146,30 | 779,68 | 144,74 | **819,46** |
| Đăng ký thành công/s | 28,72 | 192,76 | 28,34 | **202,67** |
| Tỷ lệ lỗi HTTP | 0,0541% | 0,0035% | 0,0395% | **0,0020%** |
| Số lần đạt QC pha 1 | 0/3 | 3/3 | 0/3 | **3/3** |

[p1]: https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/11bbb1315b723996206f989d0fb04e265355f823/docs/load-test-report.md
[gate]: https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/98b49bca27c0ead4a35bd0a28c6b80a72af3b10b/docs/phase-2-login-report.md
[base]: https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/9120974a769a4981d680a76b04a2369fd5c2f7b9/load/results/BASELINE.md
[perf]: https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/9120974a769a4981d680a76b04a2369fd5c2f7b9/docs/phase-2-performance.md
[h2]: https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/9fe68ff879322b1e69da641dfe5170cd9e43a094/docs/phase-2-performance.md
[h3]: https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/9fe68ff879322b1e69da641dfe5170cd9e43a094/docs/phase-3-performance.md
