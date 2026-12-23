# Kiến trúc cuối cùng · Hệ thống đăng ký học phần VNU

**Bản hợp nhất sau pha 3** · [Báo cáo kiểm tải](lich-su-thay-doi.md#bench)

## 1. Kiến trúc mặc định

```mermaid
flowchart TB
    SV["Sinh viên"] --> WEB
    AD["Quản trị viên"] --> WEB
    subgraph API["Một ứng dụng Spring Boot · Java 21 · Tomcat :8080"]
        WEB["Spring Security · ApiSecurityFilter<br/>Giới hạn tần suất · Xác minh JWT · Phân quyền"]
        WEB --> C["ApiController<br/>REST /api/v1"]
        C -->|Đăng nhập| G["LoginGate · Giới hạn theo mã đăng nhập<br/>LoginAdmissionController tùy chọn"]
        G --> R["RegistrationService"]
        C -->|Nghiệp vụ khác| R
        R --> A["AuthService<br/>BCrypt · Cấp JWT"]
        R --> P["RegistrationPeriodService<br/>Đợt đăng ký"]
        R --> S["SectionService<br/>Lớp học phần"]
        S & P -.-> T["TtlCache · Kết quả GET<br/>Lớp và đợt đăng ký · 1 giây"]
        R --> E["EnrollmentService<br/>Đăng ký · Hủy"]
        E -->|Đăng ký| I["IdempotencyService<br/>Xử lý yêu cầu gửi lại"]
        A & P & S & E & I --> D["Repository · Spring JDBC<br/>HikariCP · Tối đa 20 kết nối"]
    end
    D --> DB[("PostgreSQL 16 · 5432")]
    DB --- V[("Volume pgdata")]
    classDef entry fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef data fill:#ccfbf1,stroke:#0f766e,color:#134e4a
    class WEB,C,R entry
    class D,DB,V data
```

| Thành phần | Cấu hình mặc định |
|---|---|
| [Docker Compose](../docker-compose.yml) | 1 API, 1 PostgreSQL · Cổng máy chủ chỉ mở trên localhost |
| [Phân quyền](../src/main/java/vn/edu/vnu/registration/config/SecurityConfig.java) | Tra cứu đợt và lớp công khai · Sinh viên đăng ký và hủy · Quản trị viên cập nhật lớp và đợt |
| [Giới hạn tần suất](../src/main/java/vn/edu/vnu/registration/api/MemoryRateLimiter.java) | Bộ đếm trong bộ nhớ từng API theo IP, tài khoản và mã đăng nhập |
| [Ghi dữ liệu](../src/main/java/vn/edu/vnu/registration/config/BackendConfig.java) | REST đồng bộ · Ghi theo nhóm khi đơn có nhiều lớp · Trả kết quả sau giao dịch |

### Các giới hạn khi đăng nhập

| Biến cấu hình | Giá trị mặc định và phạm vi |
|---|---|
| `LOGIN_GATE_ENABLED`, `LOGIN_MAX_CONCURRENT` | Bật LoginGate trước giới hạn theo mã. Giá trị 0 chọn số CPU trừ 1, tối thiểu 1 suất. |
| `LOGIN_ADMISSION_ENABLED`, `LOGIN_ADMISSION_MAX_CONCURRENT` | Tắt giới hạn bổ sung của Compose perf. Khi bật, mặc định cho phép 3 lượt. |
| `AUTH_BCRYPT_ENABLED` | Bật giới hạn 8 lượt xác minh mật khẩu, 16 chỗ chờ, tối đa 200 ms. |
| `LOGIN_BCRYPT_MAX_CONCURRENT` | Mặc định 0. Giá trị dương chọn LimitedPasswordVerifier thay cho BoundedPasswordVerifier. |
| `CACHE_TTL_MS` | 1.000 ms cho GET /sections và GET /registration. Đặt 0 để tắt lớp cache này. |

## 2. Đăng nhập trước giờ mở đăng ký

```mermaid
sequenceDiagram
    actor SV as Sinh viên
    participant API as API Spring Boot
    participant DB as PostgreSQL
    SV->>API: POST /api/v1/auth/login
    API->>API: Giới hạn IP, qua LoginGate rồi kiểm tra hạn mức theo mã
    API->>DB: Tìm tài khoản
    DB-->>API: Thông tin tài khoản và mật khẩu đã băm
    API->>API: Xác minh bằng BCrypt
    API->>DB: Đọc đợt đăng ký hiện tại
    DB-->>API: loginOpensAt, opensAt, closesAt
    alt Trong khung đăng nhập và thông tin hợp lệ
        API-->>SV: Cấp JWT
    else Chưa đến giờ đăng nhập hoặc đã hết hạn
        API-->>SV: 403 LOGIN_NOT_OPEN
    end
    SV->>API: GET /api/v1/sections
    API-->>SV: Danh sách lớp và số chỗ còn lại
    SV->>API: POST /api/v1/enrollments với JWT và Idempotency-Key
    API->>API: Xác minh JWT và vai trò sinh viên
    alt Đợt OPEN và trong giờ đăng ký
        API->>DB: Thực hiện giao dịch đăng ký
        DB-->>API: Kết quả giao dịch
        API-->>SV: Trả kết quả đăng ký
    else Ngoài giờ đăng ký hoặc đợt đóng
        API-->>SV: 403 REGISTRATION_NOT_OPEN
    end
```

| Mốc thời gian | Điều kiện |
|---|---|
| [Đăng nhập](../src/main/java/vn/edu/vnu/registration/domain/auth/AuthService.java) | Từ `loginOpensAt` đến trước `closesAt` · Có thể đăng nhập sớm nếu `loginOpensAt < opensAt` |
| [Đăng ký và hủy](../src/main/java/vn/edu/vnu/registration/domain/enrollment/EnrollmentService.java) | Trạng thái `OPEN` và từ `opensAt` đến trước `closesAt` · Kiểm tra lại sau khi khóa lớp |

### 2.1. Tái sử dụng JWT và cache đợt đăng ký · `feature/khangpham`

```mermaid
flowchart TD
    V["Người dùng ảo k6"] --> T{"Có JWT còn hạn<br/>và chưa cần làm mới?"}
    T -->|Có| API["Gửi yêu cầu kèm JWT"]
    T -->|Không| A["Đăng nhập · AuthService<br/>Xác minh mật khẩu bằng BCrypt"]
    A -->|Hợp lệ| C{"Caffeine trong JVM<br/>Còn dữ liệu đợt đăng ký?"}
    C -->|Có| W["Kiểm tra khung giờ đăng nhập"]
    C -->|Không| DB[("PostgreSQL · registration_period")]
    DB --> L["Lưu kết quả vào Caffeine · TTL 1 giây"]
    L --> W
    W -->|Trong giờ| JWT["Cấp JWT cho sinh viên"]
    W -->|Ngoài giờ| X["403 · LOGIN_NOT_OPEN"]
    JWT --> API
    classDef cache fill:#ccfbf1,stroke:#0f766e,color:#134e4a
    class C,L cache
```

| Thành phần | Cách hoạt động |
|---|---|
| [Phạm vi thử nghiệm](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/2aa73b1c85c63d17fc4e3f4a72171841b347a1f9/docs/phase-2-auth.md) | Sơ đồ mô tả cấu hình JWT + Cache trên `feature/khangpham`. Bản hợp nhất đã có cache cho bước đăng nhập, mặc định tắt. |
| JWT phía k6 | Mỗi VU giữ JWT riêng, làm mới trước khi hết hạn và xóa khi gặp HTTP 401. |
| [Cache phía API](https://github.com/tohuy2710/VNU-dangkyhocphan-premium/blob/2aa73b1c85c63d17fc4e3f4a72171841b347a1f9/src/main/java/vn/edu/vnu/registration/data/RegistrationPeriodRepositoryImpl.java) | Mặc định tắt trên nhánh thử nghiệm. Bật bằng `LOGIN_PERIOD_CACHE=true` và đặt `LOGIN_PERIOD_CACHE_TTL=1s`. Chỉ bước đăng nhập đọc cache, kể cả kết quả không có đợt mở. |
| Dữ liệu lưu | Học kỳ (`term`), giờ mở đăng nhập (`loginOpensAt`), giờ mở đăng ký (`opensAt`), giờ đóng đăng ký (`closesAt`), trạng thái đợt (`status`) và giới hạn tín chỉ (`creditLimit`). |
| Cập nhật đợt | Sau khi giao dịch cập nhật thành công, API xóa cache trong JVM hiện tại. Đăng ký và hủy vẫn kiểm tra đợt trực tiếp trong PostgreSQL. GET /registration dùng cache riêng. |

#### [M8 · Kaggle · 1.000 VU · Trung bình 3 lượt mỗi cấu hình](lich-su-thay-doi.md#b8)

| Chỉ số | Baseline | JWT-only | Cache-only | JWT + Cache |
|---|---:|---:|---:|---:|
| HTTP p95 (ms) | 12.456 | 1.408 | 13.201 | **1.247** |
| HTTP p99 (ms) | 15.527 | 3.995 | 17.497 | **3.686** |
| Login p95 thành công (ms) | 15.456 | 7.909 | 17.466 | **7.511** |
| HTTP req/s | 146,30 | 779,68 | 144,74 | **819,46** |
| Đăng ký thành công/s | 28,72 | 192,76 | 28,34 | **202,67** |
| Tỷ lệ lỗi HTTP | 0,0541% | 0,0035% | 0,0395% | **0,0020%** |
| Số lần đạt QC pha 1 | 0/3 | 3/3 | 0/3 | **3/3** |

## 3. Giao dịch đăng ký học phần

```mermaid
flowchart TD
    A["POST /api/v1/enrollments<br/>Kiểm tra khóa và 1–100 mã lớp khác nhau"] --> B["Sắp xếp mã lớp · Băm nội dung<br/>Mở giao dịch · Khóa tài khoản"]
    B --> K{"Idempotency-Key<br/>của sinh viên"}
    K -->|Đã dùng, cùng nội dung| R["Trả kết quả đã lưu<br/>X-Idempotent-Replay = true"]
    K -->|Đã dùng, khác nội dung| X["409 · IDEMPOTENCY_KEY_REUSED"]
    K -->|Khóa mới| SP["Tạo savepoint"]
    SP --> C
    subgraph WORK["Xử lý toàn bộ đơn"]
    C["Kiểm tra đợt mở · Đọc các lớp đã đăng ký"]
    C --> D["Khóa lớp theo ID tăng dần<br/>Kiểm tra lại giờ mở"]
    D --> E["Kiểm tra học kỳ, trùng lớp,<br/>trùng môn, trùng ca và tín chỉ"]
    E --> F{"Số lớp trong đơn"}
    F -->|Một| G["Cập nhật sĩ số nếu còn chỗ<br/>Thêm một lượt đăng ký"]
    F -->|Nhiều| H["Cập nhật sĩ số theo nhóm<br/>Thêm các lượt đăng ký theo nhóm"]
    end
    WORK -->|Thành công| OK["201 · Danh sách đăng ký"]
    WORK -.->|Lỗi nghiệp vụ| ERR["Hoàn tác về savepoint<br/>Giữ phản hồi lỗi"]
    OK & ERR --> SAVE["Lưu kết quả theo khóa<br/>Commit và trả phản hồi"]
    classDef failure fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef success fill:#dcfce7,stroke:#16a34a,color:#14532d
    class X,ERR failure
    class OK,SAVE success
```

| Tình huống | Xử lý |
|---|---|
| [Một lớp trong đơn hết chỗ](../src/main/java/vn/edu/vnu/registration/data/EnrollmentRepositoryImpl.java) | Hoàn tác các thay đổi của cả đơn, tránh ghi một phần |
| [Lỗi kỹ thuật](../src/main/java/vn/edu/vnu/registration/domain/idempotency/IdempotencyService.java) | Hoàn tác toàn bộ giao dịch, kể cả khóa mới |
| [Hủy đăng ký](../src/main/java/vn/edu/vnu/registration/domain/enrollment/EnrollmentService.java) | Khóa tài khoản → kiểm tra đợt và lượt đăng ký → khóa lớp → kiểm tra lại đợt → hủy và giảm sĩ số → trả 204 |

## 4. Cấu hình đo hiệu năng và giám sát

```mermaid
flowchart LR
    K["k6"] -->|HTTP :8080| API["API Spring Boot"]
    API -->|JDBC| DB[("PostgreSQL 16<br/>pg_stat_statements")]
    G["Grafana :3001"] -->|Truy vấn| P["Prometheus :9090"]
    P -->|Mỗi 5 giây| M["Actuator :9091<br/>/actuator/prometheus"]
    M --- API
    F["Flyway"] -->|Cập nhật lược đồ| DB
    J["Maintenance"] -->|Dọn yêu cầu hết hạn mỗi 60 giây| DB
```

| Tùy chọn trong [Compose perf](../docker-compose.perf.yml) | Mặc định | Khi bật |
|---|---|---|
| `LOGIN_ADMISSION_ENABLED` | Tắt | Giới hạn 3 lượt đăng nhập đồng thời mỗi API, chờ tối đa 100 ms rồi trả 503 nếu hết suất |
| `SECTION_CACHE` | Tắt | Caffeine lưu tối đa 512 trang danh sách lớp trong 1 giây |
| `ENROLLMENT_BATCH` | Bật | Đơn nhiều lớp dùng một lệnh cập nhật sĩ số và một lệnh thêm đăng ký |
| `ENROLLMENT_FACTS` / `ATOMIC_SINGLE` | Tắt | Đọc ít cột hơn / thử giữ chỗ sớm cho đơn một lớp |

## 5. Thử nghiệm mở rộng nhiều API

```mermaid
flowchart LR
    U["Ứng dụng khách"] --> N["Nginx :8080<br/>least_conn"]
    N --> A["API 1"]
    N --> B["API 2 … N"]
    A & B -->|Bộ đếm tần suất| R[("Redis 7")]
    A & B -->|JDBC| D[("PostgreSQL 16<br/>Dữ liệu và khóa chống ghi trùng")]
```

| Thành phần | [Compose scale](../docker-compose.scale.yml) |
|---|---|
| Triển khai | Ghép riêng với Compose gốc · Maven `-Pscale` · Số API theo `--scale api=N` |
| [Nginx](../docker/nginx.conf) | Chọn API có ít kết nối đang hoạt động nhất · Không tự gửi lại yêu cầu sang API khác |
| Redis | Chia sẻ bộ đếm giới hạn tần suất giữa các API |
| PostgreSQL | Một cơ sở dữ liệu dùng chung · HikariCP mặc định 6 kết nối mỗi API |
