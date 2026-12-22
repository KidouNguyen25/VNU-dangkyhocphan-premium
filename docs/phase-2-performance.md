# Pha 2 · Đo hiệu năng đăng ký học phần

## Quyết định

Giữ hợp đồng REST đồng bộ, PostgreSQL và JDBC. Với nhiều lớp, khóa tài khoản rồi khóa các lớp theo ID tăng dần. Kiểm tra lại thời gian mở, trùng môn, trùng ca và tín chỉ. Gộp cập nhật sĩ số thành một `UPDATE ... RETURNING` và tạo các lượt đăng ký bằng một `INSERT ... SELECT FROM unnest`. Năm lớp cần hai lệnh ghi thay cho mười lệnh. Con số này chưa tính truy vấn đọc, khóa và idempotency.

Nếu thiếu một ID trong kết quả cập nhật, chọn ID bị thiếu đầu tiên theo thứ tự tăng dần. `IdempotencyService` rollback về savepoint và lưu lỗi nghiệp vụ cho lần gửi lại. Lỗi kỹ thuật rollback cả giao dịch. Xếp kết quả theo ID lớp để giữ thứ tự phản hồi. Đăng ký một lớp tiếp tục dùng đường ghi riêng.

Kiểm tra dữ liệu đã đăng ký dùng một vòng lặp với hai tập hợp, một bitmask và tổng tín chỉ. Với n lượt đã có và m lớp mới, kiểm tra có chi phí trung bình O(n + m), sắp xếp O(m log m). Các thử nghiệm đọc ít cột và giữ chỗ sớm bằng UPDATE vẫn có công tắc riêng.

```mermaid
flowchart LR
    API[API Spring Boot] --> R[Đọc danh sách lớp]
    R --> C{Bật cache?}
    C -->|Có| L[Caffeine tối đa 1 giây]
    C -->|Không| P[(PostgreSQL)]
    L -->|Cache miss| P
    API --> W[Đăng ký và hủy]
    W --> T[Giao dịch JDBC và savepoint]
    T --> P
    T -->|Sau commit| I[Xóa cache trang lớp]
    M[Prometheus] -->|Cổng quản trị| API
    G[Grafana] --> M
```

## Thử nghiệm đọc và ghi

Dữ liệu thô [service.csv](../load/results/phase2/service.csv) và [read.csv](../load/results/phase2/read.csv) lưu p50 và p95 từng vòng. Máy macOS ARM chạy JDK 21, PostgreSQL embedded dùng binary x86_64 qua giả lập. Mỗi số dưới đây là trung vị p95 của ba vòng sau vòng khởi động số 0. Đây là phép đo tuần tự, không suy ra được sức chịu tải đồng thời.

| Số lớp | Đọc gọn, ghi từng lớp (ms) | Đọc gọn, ghi theo nhóm (ms) |
|---:|---:|---:|
| 3 | 1,303 | 1,036 |
| 5 | 1,188 | 0,820 |
| 10 | 1,158 | 0,644 |

Mỗi vòng có 100 lần gọi service đăng ký thành công từ lịch trống, hủy ở ngoài khoảng đo. Cần thêm dữ liệu lịch sử thật trước khi bật truy vấn đọc gọn. Đường ghi nguyên tử một lớp đạt 1,081 ms so với 1,022 ms khi dùng truy vấn đọc gọn và khóa trước.

| Phép đọc | JDBC (ms) | Hibernate qua JPA (ms) |
|---|---:|---:|
| 100 lớp | 0,184 | 0,464 |
| 10 lượt đăng ký | 0,077 | 0,107 |
| 1 tài khoản | 0,034 | 0,058 |

Mỗi vòng có 300 lần gọi repository. Profile `jpa-bench` dùng native SQL với DTO projection, đối chiếu dữ liệu và kiểm tra một câu SQL mỗi lần gọi. JPA chậm hơn ở cả ba truy vấn trong phép đo này nên chỉ nằm trong test classpath của profile. Không có thay đổi schema dành cho JPA.

## Kết quả HTTP trên máy phát triển

**Đăng ký năm lớp qua HTTP** · [Sáu lượt đo dài](../load/results/phase2/http-batch.csv) dùng 24 VU, tăng 30 giây, giữ 60 giây, giảm 30 giây, ba lượt mỗi cấu hình. Cả hai cùng dùng JDBC và truy vấn đọc mặc định. Chỉ thay đổi cờ ghi theo nhóm. Mỗi VU hủy năm lượt đăng ký thành công để giải phóng chỗ cho vòng kế tiếp.

| Trung vị ba lần | Ghi từng lớp | Ghi theo nhóm | Thay đổi |
|---|---:|---:|---:|
| p95 POST đăng ký | 34 ms | 26 ms | −23,5% |
| Đăng ký nhóm thành công/s | 692,9 | 873,8 | +26,1% |
| HTTP req/s kể cả hủy | 4.158 | 5.243 | +26,1% |
| p99 HTTP | 43,27 ms | 32,82 ms | −24,1% |

P95 đăng ký dao động từ 30 đến 35 ms ở bản đối chứng và từ 26 đến 28 ms khi ghi theo nhóm. Sáu lần đo không có lỗi kỹ thuật và đều qua bảy bất biến. Đây là cơ sở bật ghi theo nhóm. Kết quả chỉ áp dụng cho dữ liệu và máy thử này.

**So sánh nhanh các cấu hình khác**

[39 lần chạy k6](../load/results/phase2/http.csv) gồm 13 cấu hình, mỗi cấu hình ba lần với 24 VU. Mỗi lần tăng một giây, giữ ba giây và giảm một giây. Từng VU đăng nhập một lần và dùng JWT cho các request tiếp theo. k6, API và PostgreSQL cùng máy, mỗi cấu hình khởi động JVM mới. Xóa đăng ký và idempotency giữa các lượt, giữ nguyên dữ liệu mẫu. Cả 39 lượt có error_rate bằng 0 và qua bảy truy vấn bất biến. Các lỗi tranh chấp hợp lệ như SECTION_FULL được tính riêng.

| Kịch bản | HTTP req/s | Đăng ký thành công/s | p95 HTTP (ms) | p95 đăng ký (ms) |
|---|---:|---:|---:|---:|
| 5 lớp, ghi từng lớp | 3.300 | 549 | 24,12 | 44,7 |
| 5 lớp, ghi theo nhóm | 4.035 | 672 | 18,99 | 34 |
| Tranh một chỗ, khóa trước | 2.720 | 165 | 13,45 | 14 |
| Tranh một chỗ, giữ chỗ sớm | 2.786 | 187 | 12,59 | 13 |
| Phân tán, platform threads | 4.500 | 2.239 | 10,16 | 13 |
| Phân tán, virtual threads | 3.648 | 1.816 | 9,55 | 11 |
| Đọc trực tiếp | 11.693 | – | 2,88 | – |
| Đọc có cache trang lớp | 10.192 | – | 3,33 | – |

Mỗi cột lấy trung vị ba lần. Một đăng ký thành công là một request 201 mới, kể cả khi đăng ký năm lớp. Khi ghi theo nhóm, p95 đăng ký giảm 23,9% và thông lượng đăng ký tăng 22,3%. Cả ba cặp đều cải thiện, nhưng các lần chạy ngắn có dao động lớn do warm-up. Kết quả này chưa đủ để xác nhận ngưỡng pha 2.

Ở kịch bản phân tán, pool 8/16/20/32/48 có p95 đăng ký lần lượt là 10/18/15/18/14 ms. Chỉ 24 VU nên chưa đánh giá được pool lớn. Tiếp tục dùng pool 20, tắt giữ chỗ sớm, Virtual Threads và cache theo mặc định. Chưa có bằng chứng ở mức tải này để đưa Redis, nhiều backend hay hàng đợi bền vào vận hành.

Testcontainers PostgreSQL 16 thử quét 100 lớp trên 50.000 dòng bổ sung, 5% cùng kỳ. Một lần EXPLAIN ANALYZE cho thấy index (term, id) giảm thời gian thực thi từ 0,152 xuống 0,056 ms. Index thử nghiệm được rollback vì chưa đo chi phí ghi và phân bố của dữ liệu triển khai.

## Cách chạy

Dùng Java 21, Maven 3.9+ và k6. Trên macOS dùng Homebrew có thể đặt `JAVA_HOME="$(brew --prefix openjdk@21)/libexec/openjdk.jdk/Contents/Home"`. Các lệnh sau dùng PostgreSQL tạm. Testcontainers cần Docker. Với Colima, đặt `DOCKER_HOST=unix://$HOME/.colima/default/docker.sock` và `TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock`.

```bash
mvn test
mvn -Dapp.enrollment.facts=true -Dapp.enrollment.atomic-single=true -Dapp.cache.sections=true -Dspring.threads.virtual.enabled=true test
mvn -Dapp.enrollment.batch=false test
mvn -Dbench=true -Dtest=BackendIntegrationTest#measureEnrollment test
mvn -Pjpa-bench -Dtest=JpaReadBenchmarkTest test
mvn -Dpg16=true -Dapi.version=1.44 -Dtest=Postgres16Test test
mvn -Dk6=true -Dtest=HttpLoadTest test
python3 load/scripts/local_matrix.py control batch --vus 24 --ramp 30s --hold 60s --output target/batch-trials
python3 load/scripts/local_matrix.py --vus 24 --hold 3s --output target/local-trials
```

Chọn thư mục output mới cho từng lần chạy. [Hướng dẫn k6](../load/README.md) mô tả cách tạo dữ liệu và dùng từng kịch bản. Lệnh sau đóng gói notebook CPU riêng tư, dùng cùng file k6 từ worktree cho cả hai phiên bản. Thay `prepare` bằng `run` để gửi, bỏ `--smoke` để chạy cấu hình 1.000 VU và quét 50–500 VU của bộ đo cũ. D6 là kịch bản riêng.

```bash
python3 -B load/experiments/phase2.py prepare --owner USERNAME --control-ref 626916c --smoke --output /tmp/vnu-preview
```

## Vận hành và rollback

| Thuộc tính Spring | Mặc định | Tác dụng |
|---|---|---|
| app.enrollment.batch | true | Gộp ghi khi có từ hai lớp |
| app.enrollment.facts | false | Đọc bốn cột để kiểm tra lịch đã đăng ký |
| app.enrollment.atomic-single | false | Thử cập nhật có điều kiện trước khi kiểm tra nghiệp vụ một lớp, rollback nếu lỗi |
| app.cache.sections | false | Tối đa 512 trang kết quả trong một giây, chỉ phục vụ GET |
| spring.threads.virtual.enabled | false | Virtual Threads trên Java 21 |
| spring.datasource.hikari.maximum-pool-size | 20 | Giới hạn kết nối mỗi instance |

Áp dụng bằng `-D` trước `-jar` hoặc dùng biến trong [Compose hiệu năng](../docker-compose.perf.yml). Khởi động lại với `ENROLLMENT_BATCH=false` trong Compose hiệu năng để trở về đường ghi cũ. Không cần đổi dữ liệu. Cấu hình mặc định dùng một backend với bộ đếm rate limit trong bộ nhớ. Profile scale có bộ đếm dùng chung riêng.

```bash
docker compose -f docker-compose.yml -f docker-compose.perf.yml up --build -d
```

Chỉ bật cấu hình này trên môi trường thử nghiệm đã có các biến PostgreSQL và JWT trong README. PostgreSQL bật pg_stat_statements. Flyway lấy schema từ initdb làm baseline 1 và áp dụng V2 để tạo hàm dọn dữ liệu. Container maintenance chạy bằng tài khoản chủ DB, mỗi phút xóa tối đa 1.000 bản ghi COMPLETED đã hết TTL. Dừng maintenance nếu cần ngừng dọn. Bản ứng dụng cũ vẫn hoạt động với V2. Chạy [sql_profile.sql](../load/scripts/sql_profile.sql) qua psql bằng tài khoản chủ trên DB thử nghiệm để xem truy vấn, khóa, deadlock và thử index trong một giao dịch rollback.

Prometheus lắng nghe localhost:9090 và Grafana localhost:3001. API chỉ cho phép đọc `/actuator/prometheus` trên cổng quản trị riêng, mặc định localhost:9091. Compose chỉ mở cổng này trong mạng Docker. Dashboard theo dõi HTTP, JDBC, pool, transaction, bcrypt, JVM heap và CPU. Số JDBC call ghi nhận các lệnh qua GenericRepositoryImpl, không bao gồm commit hay savepoint của driver.

## Kiểm tra toàn luồng

- [Lượt cục bộ 1.000 VU](../load/results/phase2/local-1000.json) dùng `mvn -Dk6=true -Dmodes=full -Dvus=1000 -Dramp=30s -Dhold=60s -Dtest=HttpLoadTest test`. Có 180.943 request, 1.492 req/s, p95 HTTP 6,46 ms, p99 HTTP 21,18 ms và p95 đăng ký 9 ms. Trong 45.204 lần đăng ký có 44.331 lần thành công, 873 lần bị từ chối đúng nghiệp vụ, 0 lỗi kỹ thuật và 7/7 bất biến đạt. Dữ liệu giả có 46 lớp, mỗi lượt chọn một lớp và hủy sau một giây. Giới hạn tốc độ được nâng riêng cho test.
- [Smoke test Kaggle 5 VU](../load/results/phase2/kaggle-smoke.json) dùng bản gốc 626916c và snapshot đang phát triển, mỗi bản có 73 request. Cả hai đạt 7/7 bất biến. Lượt ngắn chỉ xác nhận đường chạy. Tránh so trực tiếp với pha 1 vì kịch bản mới chỉ đăng nhập một lần mỗi VU và chọn lớp trên trang rộng hơn.
- Để chuẩn bị bài đo dài, thay `--smoke` bằng `--extended` trong lệnh đóng gói. Cấu hình này seed 10.000 tài khoản, chạy ba lượt mỗi mức 50, 100, 300, 500, 1.000, 2.000, 5.000 VU và D6 ở 10.000 VU. Mỗi lượt kiểm tra bảy bất biến trên database vừa đo. D6 dùng một iteration mỗi VU và kiểm tra đủ 50.000 request. Mục tiêu p95 dưới 3 giây, p99 dưới 5 giây và lỗi kỹ thuật dưới 1%.

## Kết quả đối chứng trên Kaggle CPU

[Notebook riêng tư phiên bản 1](https://www.kaggle.com/code/tohuycsuet/vnu-dkhp-load-261220-1510-704d188e) dùng 4 vCPU chung cho API, PostgreSQL và k6. Cả hai bản chạy trên JDK 21. Bản đối chứng là commit 626916c, bản thử là snapshot có batch, metrics và JDBC, trước khi bổ sung profile scale. Dùng `python3 load/scripts/summarize_phase2.py PATH_TO_RESULTS` để tính trung vị từ hai file sweep.csv của notebook. Xem [manifest](../load/results/phase2/manifest.json), [đối chứng](../load/results/phase2/kaggle-control.csv), [bản thử](../load/results/phase2/kaggle-candidate.csv) và [trung vị theo mức](../load/results/phase2/kaggle.json).

**Cả hai bản đạt ngưỡng đến 500 VU. Bản thử giảm hiệu năng toàn luồng.** Các số dưới đây là trung vị của ba lượt ở mỗi mức. Ở mức 1.000 VU, p95 HTTP tăng khoảng 60% và thông lượng giảm 16%. Một lượt chạy riêng trước khi quét tải cũng ghi nhận hồi quy, xem [kết quả khởi đầu](../load/results/phase2/kaggle-initial.json). Kịch bản toàn luồng chỉ đăng ký một lớp nên không gọi SQL batch. Không lấy kết quả batch để kết luận toàn bộ backend nhanh hơn.

| VU | p95 gốc / thử (ms) | req/s gốc / thử | p99 thử (ms) | p95 đăng nhập thử (ms) | Đạt ngưỡng bản thử |
|---:|---:|---:|---:|---:|---:|
| 50 | 6,3 / 6,8 | 74 / 74 | 9,7 | 128 | 3/3 |
| 100 | 6,9 / 8,5 | 148 / 147 | 12,4 | 131 | 3/3 |
| 300 | 8,7 / 11,7 | 440 / 439 | 21,8 | 153 | 3/3 |
| 500 | 45,8 / 98,6 | 717 / 697 | 506 | 2.174 | 3/3 |
| 1.000 | 687 / 1.097 | 899 / 754 | 7.602 | 15.299 | 0/3 |
| 2.000 | 20.296 / 26.787 | 494 / 392 | 43.898 | 49.915 | 0/3 |
| 5.000 | 60.707 / 60.175 | 47 / 56 | 60.551 | 60.175 | 0/3 |
| 10.000 | 62.676 / 59.439 | 75 / 113 | 59.957 | 59.439 | 0/3 |

Ở D6 cả sáu lượt chỉ gửi 10.000 request đăng nhập mỗi lượt. Tất cả đều thất bại, k6 không có token để gửi bốn request còn lại. Có lỗi kết nối bị đóng và timeout. Thông lượng ở hàng cuối chỉ tính request lỗi. D6 không đạt 50.000 request và không đo được độ trễ đăng ký. Cả 48 lần quét đều qua bảy truy vấn bất biến, nhưng kiểm tra khi không có lượt ghi không chứng minh năng lực đăng ký 10.000 sinh viên.

CPU Java của bản thử ở D6 đạt khoảng 370% trên tổng 400%. Các mức chạy tuần tự, reset DB giữa các lượt nhưng không khởi động lại JVM, công việc treo từ lượt trước có thể làm kết quả sau xấu hơn. Chưa tách được ảnh hưởng của chi phí thu thập metrics, logging, bcrypt và tải của k6. Không triển khai hàng đợi đăng ký 202 vào bản chính vì ở D6 lỗi đã xảy ra trước khi vào API đăng ký. Ưu tiên đánh giá đăng nhập tách biệt và so sánh tải dùng JWT cấp trước.

## Thử nghiệm bổ sung sau khi đo Kaggle

**Nginx và Redis.** Profile Maven `scale` bổ sung Jedis. Cấu hình [Compose scale](../docker-compose.scale.yml) chỉ công bố cổng API qua Nginx trên localhost. Các replica dùng chung PostgreSQL, JWT secret và bộ giới hạn tốc độ Redis. Mỗi lần tăng bộ đếm và thiết lập hạn 60 giây được xử lý bằng một script Lua nguyên tử. Nếu Redis không sẵn sàng, API trả 503. Cấu hình này giả định chỉ proxy tin cậy mới được chuyển header vào backend, cần giữ mạng Docker biệt lập.

```bash
bash load/scripts/scale_smoke.sh
python3 load/scripts/local_matrix.py single queue --vus 24 --hold 5s --output target/queue-trials
```

Script đầu tạo stack tạm với các cổng localhost 18339 và 15499, tăng giới hạn riêng cho dữ liệu giả, tự dọn container và volume thử nghiệm. Cần Docker Compose hỗ trợ `!reset` và thư mục home được Docker chia sẻ. Nếu chạy thủ công, dùng `docker-compose.yml` cùng `docker-compose.scale.yml`, đặt `REDIS_PASSWORD` và `DB_POOL_SIZE` cho từng replica rồi chạy `up --build --scale api=2`. Không kết hợp với overlay perf trong phép đo này.

[Chín lượt đo Docker](../load/results/phase2/scale.csv) dùng 30 VU, mỗi lượt tăng 2 giây, giữ 6 giây và giảm 2 giây. Tổng pool cố định 18 kết nối, Docker có 2 CPU. Các lượt này chỉ kiểm tra chức năng và hành vi ở tải nhỏ. Một phần lượt 3 replica trùng thời gian với phép thử queue trên máy chủ. Chưa có cơ sở để triển khai scale-out.

| Replica | req/s | p95 HTTP (ms) | p95 đăng ký (ms) |
|---:|---:|---:|---:|
| 1 | 50,7 | 55,0 | 10 |
| 2 | 50,7 | 55,9 | 10 |
| 3 | 48,6 | 82,7 | 47,3 |

Chín lượt đều đạt 7/7 bất biến, không có lỗi kỹ thuật. Với ba replica, bốn lần đăng nhập đầu bằng cùng tài khoản thành công, lần thứ năm trả 429 như cấu hình. Khi dừng Redis, GET đăng ký trả 503.

**Hàng đợi.** Profile test `queue-bench` nạp prototype variant4 trên test classpath. [Sáu lượt tranh một chỗ](../load/results/phase2/queue.csv) cho trung vị p95 từ lúc gửi đến khi biết kết quả là 13 ms với API đồng bộ và 254 ms với hàng đợi 202. Client poll mỗi 250 ms và chỉ hủy sau khi biết kết quả, nên việc hoàn trả chỗ cũng chậm theo. Đây là kết quả của prototype trong bộ nhớ ở 24 VU. Không suy rộng sang mọi kiến trúc hàng đợi. Không thêm queue bền, bảng ticket hay endpoint 202 vào JAR chính.

**Giám sát.** Đã khởi chạy Compose hiệu năng riêng, xác nhận Flyway baseline 1 và migration 2 thành công, maintenance gọi được hàm dọn bản ghi, Prometheus báo target UP và Grafana trả database ok. Trên Colima, thư mục source bind mount phải được chia sẻ với VM.
