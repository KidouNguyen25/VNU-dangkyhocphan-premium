# Pha 2: các thay đổi kỹ thuật để tăng hiệu năng

Tài liệu ghi lại từng thay đổi kỹ thuật của pha 2 nhằm tăng hiệu năng. Với mỗi thay đổi có: vấn đề nó giải quyết, cách làm, nơi sửa trong code, cấu hình, số đo và cái giá phải trả. Số liệu chi tiết từng lần chạy nằm ở `load/results/BASELINE.md` và `load/results/kaggle/`.

## 1. Kết quả chính

Kaggle 4 vCPU, k6 + API + PostgreSQL chạy chung máy, `full_scenario.js` (cách đo pha 1: mỗi vòng đăng nhập lại), 1000 VU. Mỗi cấu hình 3 lượt lặp, chạy xen kẽ.

| Chỉ số | Pha 1 (`docs/load-test-report.md`) | Pha 2, cấu hình mặc định | Pha 2, cấu hình khuyến nghị (mục 4) |
|---|---|---|---|
| req/s trung bình | 114.6 | 123.1 | **940.4** (8.2×) |
| Lượt đăng ký thành công/giây | chưa đo | 24.1 | **188.1** (7.8×) |
| p95 / p99 toàn hệ thống | 13.4 s / 16.3 s | 13.1 s / 14.8 s | **1.08 s / 1.46 s** |
| Đăng nhập p95 | 16.2 s | 14.8 s | 1.2 s |
| Tỷ lệ lỗi | 0.03 % | 0 % | 0 % |
| Ngưỡng QC của script (p95 < 3 s, p99 < 5 s, lỗi < 10 %) | Không đạt | Không đạt | **Đạt** |
| Bất biến dữ liệu a..g | PASS | PASS | PASS (mọi lần chạy) |

Cột "mặc định" lấy từ gốc của vòng 2, cột "khuyến nghị" lấy từ cấu hình +J của vòng 3. Mỗi số là trung vị của 3 lượt lặp.

Cấu hình mặc định đã gồm cache 1 s, trả 503 khi hết kết nối DB và giới hạn Tomcat. Pha 2 đo trên dữ liệu mà mỗi tài khoản có salt riêng, giống dữ liệu thật. Seed của pha 1 dùng chung một hash cho mọi tài khoản.

## 2. Điểm nghẽn

Đo `full_scenario.js` và phân tích từng cửa sổ 30 s của lượt 10 000 VU cho thấy:

- Mỗi lần đăng nhập tốn một lượt BCrypt cost 10, khoảng 50–100 ms CPU. Máy 4 CPU chỉ băm được khoảng **25 lượt mỗi giây**.
- Kịch bản pha 1 cho mỗi VU đăng nhập lại ở mọi vòng. Vì vậy số lượt đăng ký thành công mỗi giây gần bằng đúng số lượt đăng nhập thành công mỗi giây.
- Trong lúc đăng nhập dồn dập, CPU luôn ở 97–99 %. Xem lớp, đăng ký và hủy phải chờ CPU nên chậm theo (p95 đăng ký 10 s). Khi không còn đăng nhập, cùng luồng đăng ký đạt khoảng 970 req/s với p95 2.3 s.

Kết luận: tối ưu luồng đăng ký (mục 3.1–3.4) chỉ thay đổi kết quả rất ít. Muốn tăng rõ thì phải giảm chi phí đăng nhập (mục 3.5–3.6).

## 3. Các thay đổi

Δ là hiệu ghép cặp theo lượt lặp, ghi dạng trung vị [thấp nhất đến cao nhất] của 3 lượt. "Bật riêng" là so với gốc của vòng đo. "Giữ trong bản ghép" là bản bật đủ các thay đổi so với bản đủ trừ đúng thay đổi đó.

### 3.1. Trả 503 + `Retry-After` khi hết kết nối DB (đã có từ trước, commit `542c9be`)

- **Vấn đề:** khi pool HikariCP hết kết nối, `CannotCreateTransactionException` không kế thừa `DataAccessException` nên rơi xuống handler chung và trả 500.
- **Cách làm:** `ApiExceptionHandler.database` bắt cả hai loại ngoại lệ và trả 503 kèm `Retry-After: 1`. Thời gian chờ kết nối đặt qua `DB_CONNECTION_TIMEOUT_MS`.
- **Kết quả:** không còn 500 khi quá tải. Client gửi lại với cùng `Idempotency-Key` mà không bị đăng ký hai lần.

### 3.2. Cache `GET /sections` và `GET /registration` (S2 đã có; vòng 1 thử TTL 3 s)

- **Cách làm:** `TtlCache` trong bộ nhớ, đặt trước `SectionService` và `RegistrationPeriodService`, TTL qua `CACHE_TTL_MS`.
- **Tính đúng:** số chỗ hiển thị có thể lệch tối đa bằng TTL. Khi đăng ký, chỗ trống vẫn được kiểm tra trong giao dịch với khóa hàng, nên không bao giờ đăng ký quá sĩ số.
- **Số đo:**
  - `enroll_only.js` 1000 VU: cache 1 s tăng thông lượng từ 390 lên 428 req/s.
  - Vòng 1, TTL 3 s so với 1 s: Δ đăng ký thành công/giây −0.40 [−0.74 đến +0.59], nằm trong nhiễu; p95 của đăng ký giảm 1.0 s.

### 3.3. Giới hạn hàng đợi (vòng 1, ký hiệu Q)

- **Cách làm:** `TOMCAT_THREADS_MAX=100` (mặc định 200) và `DB_CONNECTION_TIMEOUT_MS=2000` (mặc định 5000). Ít luồng hơn thì ít request tranh nhau CPU và pool 20 kết nối cùng lúc. Request chờ kết nối quá 2 s nhận 503 sớm.
- **Số đo:** Δ +0.27 [−0.38 đến +0.54] lượt/giây, tức là thông lượng không đổi. p95 giảm 1.8 s.

### 3.4. Gộp truy vấn đăng ký và hủy (vòng 1, ký hiệu S, commit `7ae1169`)

- **Cách làm:** `EnrollmentRepositoryImpl` dùng một câu SQL có CTE thay cho hai câu riêng.
  - Đăng ký: `WITH seat AS (UPDATE section ... WHERE enrolled_count < capacity RETURNING id) INSERT INTO enrollment SELECT ... FROM seat RETURNING ...`. Kết quả rỗng nghĩa là lớp đã đầy (409 `SECTION_FULL`).
  - Hủy: `WITH gone AS (DELETE ... RETURNING section_id), seat AS (UPDATE section ... WHERE id IN (SELECT section_id FROM gone)) SELECT counts`.
- **Tính đúng:** thứ tự khóa (tài khoản, rồi lớp) và giao dịch giữ nguyên. Test đăng ký và hủy đồng thời, cùng test rollback khi lỗi kỹ thuật, đều qua.
- **Số đo:** Δ −0.03 [−0.35 đến +0.86], nằm trong nhiễu; p95 của đăng ký giảm 0.7 s. Câu đăng ký vốn đã nguyên tử, nên chỉ bớt được một vòng gọi DB mỗi lớp.

### 3.5. Nhớ lần kiểm tra mật khẩu đúng (vòng 2, ký hiệu V, commit `dd70120`)

- **Vấn đề:** cùng một sinh viên đăng nhập lại (token hết hạn, bấm lại khi hệ thống chậm, mở nhiều tab) và lần nào cũng phải băm BCrypt lại từ đầu.
- **Cách làm:** `CachingPasswordVerifier` bọc quanh bộ kiểm tra BCrypt.
  - BCrypt là hàm thuần: cùng (mật khẩu, hash) luôn cho cùng kết quả. Lớp này nhớ `HMAC-SHA256(khóa ngẫu nhiên, hash ‖ mật khẩu)` của lần kiểm tra **đúng** trong `LOGIN_VERIFY_CACHE_TTL_MS`.
  - Lần sau cùng cặp đó trả kết quả ngay, không chiếm lượt BCrypt.
  - Giới hạn 100 000 mục; khi đầy thì xóa hết.
- **An toàn:**
  - Chỉ nhớ kết quả đúng. Mật khẩu sai luôn qua BCrypt, nên dò mật khẩu không nhanh hơn.
  - Tài khoản không tồn tại vẫn băm hash giả, nên không lộ tài khoản nào có thật.
  - Không lưu mật khẩu hay hash dạng rõ. Khóa HMAC sinh ngẫu nhiên khi khởi động và chỉ nằm trong RAM.
  - Hash là một phần của khóa nhớ, nên đổi mật khẩu làm mục cũ hết hiệu lực.
  - Cái giá: ai đọc được bộ nhớ tiến trình thì có HMAC của các mật khẩu đúng gần đây. Nhưng người đó cũng đọc được khóa JWT và mọi request, nên rủi ro tăng thêm nhỏ.
- **Lưu ý về con số:** `full_scenario.js` đăng nhập lại khoảng 4 s một lần với cùng tài khoản, nên gần như mọi lần sau lần đầu đều trúng cache. Người dùng thật đăng nhập lại ít hơn, nên lợi ích thực tế nhỏ hơn con số đo. Lợi ích lớn nhất là lúc mở cổng đăng ký, khi sinh viên bấm đăng nhập liên tục.
- **Số đo:**
  - Bật riêng: Δ **+101.0** [+98.7 đến +111.8] lượt đăng ký/giây (24 lên 125). p95 từ 13.1 s xuống 2.8 s.
  - Giữ trong bản ghép: Δ +58.4 [+56.9 đến +69.2].

### 3.6. BCrypt cost 8 thay vì 10 (vòng 2, ký hiệu B, commit `dd70120`)

- **Cách làm:**
  - Hash mật khẩu lưu với cost 8, nên mỗi lần băm rẻ hơn khoảng 4 lần.
  - `BCRYPT_COST` đặt cost của hash giả dùng cho tài khoản không tồn tại. Cost này phải bằng cost của hash thật để thời gian trả lời như nhau.
  - Spring kiểm tra theo cost ghi trong từng hash, nên hash cũ cost 10 vẫn dùng được trong lúc chuyển dần.
- **An toàn:** OWASP khuyến nghị cost tối thiểu 10. Cost 8 làm việc dò mật khẩu offline (khi lộ bảng `account`) nhanh hơn 4 lần. **Đây là quyết định bảo mật, cần nhóm và người phụ trách đăng nhập đồng ý.** Chưa đổi mặc định và seed vẫn dùng cost 10.
- **Số đo:**
  - Bật riêng: Δ **+44.0** [+40.7 đến +46.2] (24 lên 68). p95 3.3 s.
  - Giữ trong bản ghép: chỉ +3.5 [−0.2 đến +16.1], vì khi đã có V thì ít khi phải băm.

### 3.7. Giới hạn số lượt BCrypt chạy cùng lúc (ký hiệu L và W, commit `7ae1169`)

- **Cách làm:** `LimitedPasswordVerifier` dùng semaphore, cho tối đa `LOGIN_MAX_CONCURRENT` lượt BCrypt chạy cùng lúc. Lượt nào chờ quá `LOGIN_WAIT_MS` thì nhận 503 `LOGIN_BUSY` kèm `Retry-After`. Cache ở mục 3.5 nằm trước semaphore.
- **Số đo, cả hai cách đều có hại:**
  - **L** (4 lượt, từ chối ngay): Δ −6.5 [−7.0 đến −5.7]. Chỉ 2.7 % lượt đăng nhập thành công, 88 % request là 503. Mỗi giây CPU phải xử lý khoảng 700 lượt bị từ chối, vì k6 gửi lại sau 1 s.
  - **W** (4 lượt, hàng đợi 30 s, 1200 luồng): Δ −2.0 [−2.2 đến −1.2]. p95 lên 30 s, 10 % lượt đăng nhập hết hạn chờ. Trong bản ghép: −42.9.
- **Kết luận:** giữ mặc định `LOGIN_MAX_CONCURRENT=0` (tắt). Giới hạn đồng thời không làm CPU băm nhanh hơn, chỉ đổi chỗ xếp hàng. Muốn dùng thì client phải tôn trọng `Retry-After` thay vì gửi lại sau 1 s.

### 3.8. Tinh chỉnh JVM, luồng, log và pool (vòng 3)

Gốc là cấu hình khuyến nghị của vòng 2 (V+B trên Q+C+S), 173.5 lượt đăng ký thành công/giây.

- **J. ParallelGC, heap cố định** (`-XX:+UseParallelGC -Xms2g -Xmx2g`):
  - Trên 4 CPU, ParallelGC tốn ít CPU hơn G1 vì không chạy luồng đánh dấu song song với ứng dụng. Heap cố định nên JVM không phải co giãn heap.
  - Số đo: Δ **+14.3** [+9.4 đến +18.1] lượt/giây (+8 %), p95 −0.12 s, p99 −0.18 s.
  - Cái giá: mỗi lần dọn rác thì dừng toàn bộ ứng dụng (stop-the-world). Với heap 2 GB và dữ liệu sống ít thì mỗi lần dừng ngắn, nhưng heap càng lớn thì càng dừng lâu.
- **T. Virtual threads** (`spring.threads.virtual.enabled=true`):
  - Số đo: hệ thống gần như đứng: Δ −167.9 lượt/giây, p95 60 s, CPU chỉ 20 %.
  - Nguyên nhân: `TtlCache.get` truy vấn DB bên trong `synchronized`. Trên Java 21, virtual thread chờ trong `synchronized` bị ghim vào luồng mang, và chỉ có 4 luồng mang. Khi các request `GET /sections` cùng chờ một slot thì ghim hết 4 luồng, nên những virtual thread đang giữ kết nối DB không được chạy tiếp.
  - Muốn dùng virtual threads thì phải đổi `synchronized` sang `ReentrantLock` (cả trong `MemoryRateLimiter`), hoặc lên Java 24+, nơi `synchronized` không còn ghim. BCrypt là việc nặng CPU và không nhường luồng, nên cũng có thể chiếm hết luồng mang.
- **G. Bỏ dòng log INFO mỗi request:** Δ −1.3 [−9.7 đến +7.7], nằm trong nhiễu. Ghi khoảng 900 dòng mỗi giây không phải điểm nghẽn, nên giữ log.
- **P. Pool DB 10 thay vì 20:** Δ −2.4 [−7.6 đến +2.9], nằm trong nhiễu. Giữ 20.

## 4. Cấu hình khuyến nghị

| Biến | Giá trị | Mặc định trong code | Ghi chú |
|---|---|---|---|
| `LOGIN_VERIFY_CACHE_TTL_MS` | 600000 (10 phút) | 0 | Thay đổi có tác dụng lớn nhất |
| `BCRYPT_COST` + hash cost 8 | 8 | 10 | Cần nhóm đồng ý (mục 3.6). Không có thì vẫn đạt ngưỡng p95 với V: 125 lượt/s, p95 2.8 s, nhưng p99 7.6 s |
| `TOMCAT_THREADS_MAX` | 100 | 200 | |
| `DB_CONNECTION_TIMEOUT_MS` | 2000 | 5000 | |
| `CACHE_TTL_MS` | 3000 | 1000 | |
| `LOGIN_MAX_CONCURRENT` | 0 | 0 | Không bật (mục 3.7) |
| Cờ JVM | `-XX:+UseParallelGC -Xms2g -Xmx2g` | G1, `-Xmx2g` | Mục 3.8 |
| `SPRING_THREADS_VIRTUAL_ENABLED` | false | false | Chưa dùng được với Java 21 (mục 3.8) |

Với cấu hình này, 1000 VU trên Kaggle 4 vCPU đạt 188 lượt đăng ký thành công/giây, 940 req/s, p95 1.08 s, p99 1.46 s, không lỗi, bất biến PASS (vòng 3). Không có J: 174 lượt/giây, p95 1.2 s (vòng 2).

## 5. Cách đo lại

- Kernel Kaggle chạy bằng script: `load/kaggle_ablation/bench.py` (vòng 1: L, Q, C, S), `bench2.py` (vòng 2: V, B, W, trên gốc Q+C+S) và `bench3.py` (vòng 3: J, T, G, P, trên gốc V+B+Q+C+S).
- Đẩy lên Kaggle bằng `kaggle kernels push -p <thư mục có bench*.py và kernel-metadata.json>`; cần bật Internet cho kernel.
- k6 dùng `bench_full.js`, bọc `full_scenario.js` và thêm submetric `http_reqs{status:201}`, `http_reqs{status:503}`, `checks{check:login status is 200}`. Số 201 của k6 được đối chiếu với `idempotency_record.response_status = 201` trong DB.
- Kết quả: `load/results/kaggle/ablation/`, `ablation2/`, `ablation3/`.
