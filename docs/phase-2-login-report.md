# Báo cáo pha 2: cải tiến đăng nhập bằng vách ngăn `LoginGate`

Báo cáo này so sánh backend trước và sau khi cải tiến đăng nhập. Số liệu đo trên Kaggle CPU, cùng cách dựng với pha 1: backend, PostgreSQL và k6 chạy chung một máy 4 vCPU, Java chạy với `-Xmx2g`. Mục 1 giải thích bằng lời thường. Các mục sau đi vào thiết kế, cách đo và số liệu.

| Trường | Giá trị |
|---|---|
| Bản trước | `11bbb13` (`main` lúc bắt đầu pha 2) |
| Bản sau | `a393f86` (nhánh `feat/login-gate`) |
| Công cụ đo | `load/notebooks/loadtest_login_kaggle.ipynb`, chạy `load/phase2/login_bench.py` |
| Thời điểm chạy | 10/12/2026, 22:22 đến 01:34 ngày 11/12 (UTC+7), Kaggle "Save & Run All", Version 1 |
| Số lần đo | Mỗi kịch bản 2 lần, lần 2 đổi thứ tự phiên bản; số trong bảng là trung bình 2 lần |
| Số liệu gốc | `docs/assets/phase-2-login/data/` (bảng tổng hợp, CSV, thông tin máy) |

## Tóm tắt

| Câu hỏi | Trước | Sau (mặc định P = 3) |
|---|---|---|
| 10 000 sinh viên đăng nhập dồn trong 100 giây (S3): bao nhiêu người đăng nhập được, tức nhận được token | **1 840 (18 %)**; 8 143 người hết 10 phút (giới hạn của kịch bản) vẫn chưa đăng nhập được | **10 000 (100 %)**; người cuối cùng đăng nhập được ở giây thứ 481 tính từ lúc bắt đầu đo |
| Cũng tình huống đó: mỗi sinh viên chờ bao lâu từ lần bấm đầu tiên đến khi đăng nhập được (p50 / p95) | 32,5 s / 57,3 s, nhưng chỉ tính 18 % người đăng nhập được | 183 s / 409 s; mỗi lần bấm vẫn được trả lời trong khoảng 2 s (token, hoặc 503 kèm giờ hẹn quay lại) |
| Cũng tình huống đó: máy chủ làm phí bao nhiêu | 24 720 lượt kiểm mật khẩu cho những lần gửi mà ứng dụng đã hủy vì chờ quá 60 s, tức **93 %** công sức | **0** |
| Kịch bản pha 1, 1000 VU: p95 thời gian đăng ký học phần | 10,7 s | **0,03 s** |
| Kịch bản pha 1, 1000 VU: p95 thời gian đăng nhập thành công | 20,0 s | **2,1 s** |
| Kịch bản pha 1, 1000 VU: lỗi 500/503 do chờ kết nối cơ sở dữ liệu quá 5 s | 31 lỗi (2 lần đo) | **0** |
| Kịch bản pha 1, 1000 VU: lượt đăng ký thành công mỗi giây (kịch bản bắt đăng nhập lại ở mỗi vòng, nên con số này chính là số lượt đăng nhập thành công mỗi giây) | 22,0 | 17,1 (**−22 %**, xem mục 5.3 và 6) |
| Quá tải đăng nhập (S2: 100 lượt/giây trong 60 s, mỗi lượt gửi một lần, không thử lại): lượt thành công mỗi giây và p95 thời gian phản hồi của chúng | 24,3 lượt/s, p95 47,6 s | 20,7 lượt/s, p95 1,6 s |

Báo cáo dùng hai loại thời gian, cần phân biệt:
- **Thời gian phản hồi**: của *một lần gửi*, từ lúc gửi đến lúc nhận trả lời.
- **Thời gian chờ token**: của *một sinh viên*, từ lần gửi đầu tiên đến khi nhận token. Nó gồm mọi lần bị 503 hoặc hết hạn và thời gian chờ giữa các lần.

p95 nghĩa là 95 % số lượt nhanh hơn con số đó.

Đổi lại, sau cải tiến đăng nhập không còn làm sập phần còn lại của hệ thống, độ trễ có trần, và bão đăng nhập không còn sụp đổ. Cái giá phải trả: với P = 3, thông lượng đăng nhập thấp hơn bản trước khoảng 15 %, vì một luồng CPU được chừa cho các request khác. Đặt P = 4 thì thông lượng ngang bản trước (24,9 so với 24,3 lượt/s) và bão 10 000 người xong sau 406 s. Riêng kịch bản pha 1 thì chưa đo với P = 4 (mục 7).

Cần lưu ý khi đọc số của kịch bản pha 1 (S1): ở mỗi vòng, sinh viên ảo đều đăng nhập lại và nhận JWT mới, dù token cũ còn hạn 60 phút. Vì vậy S1 thực chất là một trận bão đăng nhập kéo dài, và thông lượng đăng ký trong S1 chính là thông lượng đăng nhập (mục 2.2 và 5.3).

## 1. Giải thích dễ hiểu

**Đăng nhập tốn gì.** Máy chủ không lưu mật khẩu thật, chỉ lưu "dấu vân tay" của mật khẩu, tạo bằng thuật toán BCrypt. BCrypt cố ý chạy chậm để kẻ trộm cơ sở dữ liệu không đoán mật khẩu nhanh được. Mỗi lần đăng nhập, máy chủ phải tính lại dấu vân tay một lần. Trên máy Kaggle, một lần tính mất khoảng 125 ms CPU. Máy có 4 vCPU, nên kể cả khi không làm việc gì khác, mỗi giây máy cũng chỉ kiểm được tối đa khoảng 26 lượt đăng nhập.

**Bản trước.** Ai đến cũng được nhận vào làm ngay, tối đa 200 người cùng lúc, số còn lại xếp hàng không giới hạn. 200 người cùng chia 4 vCPU nên ai cũng chậm. Mỗi lượt vẫn tốn 125 ms CPU, nhưng phải chờ đến lượt dùng CPU nên kéo dài vài giây. Khi số người đến mỗi giây vượt quá 26:
- Hàng ngày càng dài, người đứng cuối phải chờ hàng chục giây.
- Quá 60 giây chưa có trả lời, ứng dụng của sinh viên hủy lần gửi đó rồi gửi lại, và lần gửi mới đứng cuối hàng.
- Máy chủ không biết lần gửi cũ đã bị hủy. Tới lượt, nó vẫn kiểm mật khẩu và cấp token, rồi gửi vào một kết nối không còn ai nghe.
- Đến một lúc, gần như mọi lần kiểm mật khẩu đều dành cho lần gửi đã bị hủy. Máy bận 100 % mà không ai đăng nhập được.

Hiện tượng này gọi là **sụp đổ do nghẽn**. Trong khi đó, mọi việc khác như đăng ký học phần hay xem lớp cũng phải chờ CPU nên chậm theo.

**Bản sau.** Giống một quầy có 3 người phục vụ (P = 3) và 30 ghế chờ (Q = 30):
- Hết ghế thì trả lời ngay "đông quá, quay lại sau X giây" (mã 503 kèm `Retry-After: X`). Câu trả lời này không tốn công kiểm mật khẩu.
- Một vCPU còn lại được chừa cho các việc khác, nên đăng ký học phần vẫn nhanh.
- Thời gian hẹn quay lại được tính theo một lịch: mỗi giây chỉ hẹn khoảng 1,5 lần số người quầy phục vụ được trong một giây. Không có cảnh hàng nghìn người cùng quay lại một lúc.

## 2. Điểm nghẽn, đo bằng số

### 2.1 BCrypt trên máy Kaggle

Số đo của `load/phase2/BcryptBench.java`, chạy bằng chính thư viện `spring-security-crypto` trong jar. Tài khoản mẫu được băm với cost 10 (2^10 vòng), giống `seed_dev.sql`.

| cost | ms mỗi lần (1 luồng) |
|---:|---:|
| 8 | 31,2 |
| 10 | **124,6** |
| 12 | 495,2 |

Với cost 10, cho T luồng cùng băm trong 5 giây:

| Số luồng T | Lượt/giây | ms mỗi lượt, trung bình | ms mỗi lượt, p95 |
|---:|---:|---:|---:|
| 1 | 8,0 | 124 | 125 |
| 2 | 16,0 | 125 | 127 |
| 3 | 21,0 | 141 | 151 |
| 4 | **26,5** | 151 | 154 |
| 6 | 26,1 | 228 | 304 |
| 8 | 26,3 | 299 | 308 |
| 16 | 26,1 | 595 | 692 |
| 64 | 26,2 | 2 160 | 2 617 |
| 200 | 26,3 | **4 118** | 5 022 |

`lscpu` cho thấy 4 vCPU của Kaggle là **2 lõi thật, mỗi lõi 2 luồng phần cứng (hyper-threading)**:
- Từ 1 lên 2 luồng, thông lượng tăng gấp đôi.
- Luồng thứ 3 và thứ 4 chạy chung lõi với luồng khác, chỉ thêm khoảng 65 % (từ 16 lên 26,5 lượt/s).
- Trên 4 luồng, thông lượng không tăng nữa. Mỗi lượt chỉ dài thêm: 200 luồng cùng băm thì mỗi lượt mất trung bình 4,1 s, mà tổng số lượt mỗi giây vẫn là 26,3.

Đây chính là cách bản trước chạy: Tomcat có 200 luồng, và mọi luồng đều có thể đang băm.

### 2.2 Đăng nhập chiếm bao nhiêu CPU

JFR (Java Flight Recorder) lấy mẫu CPU của Java trong kịch bản pha 1 ở 500 VU:

| Phiên bản | Phần mẫu CPU Java nằm trong `BCrypt` |
|---|---:|
| Trước | 95,2 % |
| Sau | 95,6 % |

Hàm nóng nhất là `BCrypt.key`, chiếm 94–95 %. Như vậy trong kịch bản pha 1, gần như toàn bộ CPU của Java dùng để kiểm mật khẩu. Đăng ký học phần, xem lớp và truy vấn cơ sở dữ liệu cộng lại chỉ khoảng 5 %. Cải tiến không làm BCrypt rẻ hơn, nên tỷ lệ này gần như không đổi. Cái thay đổi là **ai được dùng CPU, khi nào**.

Tỷ lệ này cao như vậy một phần do cách viết kịch bản pha 1. Mỗi vòng của một VU đều bắt đầu bằng `POST /auth/login` để lấy JWT mới, dù JWT cấp ở vòng trước còn hạn 60 phút (`JwtTokenGateway`: HS256, 60 phút, không có refresh token). Ngoài thời gian chờ trả lời, mỗi vòng chỉ nghỉ hai lần `sleep(1)`, nên VU nào cũng đăng nhập lại sau vài giây:
- Ở bản sau, chỉ 100 VU đã gửi khoảng 34 lần đăng nhập mỗi giây, vượt sức chứa khoảng 21 lượt/s của cổng. Ở 1000 VU là khoảng 700 lần mỗi giây.
- Bản trước trả lời chậm nên VU gửi thưa hơn, nhưng hàng chờ đăng nhập lúc nào cũng đầy.

Sinh viên thật đăng nhập một lần rồi dùng token đó cho mọi thao tác trong 60 phút. Vì vậy, trong S1, cả mức chậm của bản trước lẫn mức cải thiện của bản sau đều lớn hơn khi dùng thật. Tình huống thật gần nhất là S3: cả trường cùng đăng nhập lúc mở đợt.

### 2.3 Cơ chế sụp đổ ở bản trước

1. Tomcat nhận kết nối vào một hàng đợi không giới hạn thực tế: tối đa 8 192 kết nối, cộng hàng chờ `accept` của hệ điều hành. Nó chạy tối đa 200 luồng.
2. Mỗi luồng đăng nhập chạy BCrypt khoảng 125 ms CPU liên tục. Bộ lập lịch Linux chia đều CPU, nên với N luồng đăng nhập trên 4 vCPU, mỗi lượt kéo dài khoảng N × 125 ms / 4. Mọi lượt cùng chậm đi, thay vì người đến trước xong trước.
3. Khi lượt đến mỗi giây λ vượt sức xử lý μ ≈ 26 lượt/s, hàng đợi tăng thêm (λ − μ) người mỗi giây. Thời gian chờ tăng không giới hạn (định luật Little: W ≈ số người trong hệ thống / μ).
4. Khi thời gian chờ vượt thời hạn của client (k6 mặc định 60 s), client hủy và gửi lại. Máy chủ không biết client đã hủy nên vẫn băm, rồi gửi kết quả vào một kết nối đã đóng.
5. Các request khác như `POST /enrollments` cần CPU để chạy, và cần kết nối từ pool cơ sở dữ liệu (20 kết nối). Luồng đang giữ kết nối cũng phải chờ CPU nên trả kết nối chậm. Request sau chờ quá 5 s thì lỗi `CannotGetJdbcConnectionException` (503) hoặc `CannotCreateTransactionException` (500), như đã ghi nhận ở mục 5.3.

## 3. Thiết kế cải tiến

### 3.1 Vách ngăn `LoginGate`

Mã: `src/main/java/vn/edu/vnu/registration/api/LoginGate.java`, gọi trong `ApiController.login`.

```java
try (var permit = loginGate.enter()) {          // 1. xin suất; đầy thì ném 503 LOGIN_BUSY
    limiter.login(request.code());              // 2. giới hạn 10 lần/phút theo mã đăng nhập
    if (password > 72 byte) throw 400;          // 3. kiểm tra đầu vào
    return service.login(code, password);       // 4. đọc DB + BCrypt + phát JWT
}                                               // 5. luôn trả suất, kể cả khi lỗi 400/401/403
```

`enter()` hoạt động như sau:
- Biến đếm `inside` (`AtomicInteger`) đếm số lượt đang chạy cộng đang chờ. Vượt `P + Q` thì từ chối **ngay**, không chờ.
- Còn chỗ thì chờ một suất trong `Semaphore(P, fair = true)` tối đa `maxWait` (2 s). Semaphore công bằng nên ai chờ trước được trước. Hết 2 s mà chưa có suất thì từ chối.
- Suất trả về là một `AutoCloseable`. `close()` chỉ có tác dụng một lần (`AtomicBoolean`), nên gọi hai lần cũng không trả thừa suất.

Một số quyết định thiết kế:
- **Cổng đứng trước giới hạn tốc độ theo mã.** Lượt bị 503 không tính vào hạn mức 10 lần mỗi phút, nên sinh viên thử lại nhiều lần trong lúc đông vẫn không bị khóa 429.
- **Không đọc cơ sở dữ liệu trước khi trả 503.** Câu trả lời 503 không phụ thuộc mã đăng nhập có tồn tại hay không, nên không làm lộ tài khoản.
- **Không đổi tầng nghiệp vụ, cơ sở dữ liệu, cost BCrypt hay mã băm đã lưu.** Hợp đồng API chỉ thêm mã 503 `LOGIN_BUSY` kèm header `Retry-After` và `details.retryAfter` (đã ghi trong `docs/API-SPECIFICATION.md` và OpenAPI).
- **Mặc định P = số CPU − 1.** Khi đăng nhập chiếm hết suất, vẫn còn một CPU cho đăng ký học phần, xem lớp, PostgreSQL và JVM.

### 3.2 Retry-After thích ứng

Nếu mọi lượt bị từ chối đều được hẹn "1 giây nữa", thì khi có N người đang chờ, mỗi giây máy chủ nhận N lượt gửi lại chỉ để trả 503. Mục 5.2 đo được điều này: đỉnh 7 143 yêu cầu/giây, và chỉ 63 % sinh viên có token.

Cổng giữ một **lịch hẹn theo từng giây** cho khoảng `[retry-after-seconds, retry-after-max-seconds]`, mặc định 1–60 s:
- Mỗi giây nhận tối đa `ngân sách = ⌈1,5 × P / t̄⌉` lượt hẹn. Trong đó t̄ là thời gian giữ suất trung bình, tính bằng trung bình trượt mũ với trọng số 0,2; trước khi đo được thì giả định 0,1 s.
- Lượt bị từ chối được hẹn vào giây sớm nhất còn chỗ. Hết chỗ trong cả khoảng thì hẹn giây cuối.
- Lịch là hai mảng vòng `long[]` và `int[]` dài `max + 1` phần tử, khóa bằng một `synchronized` ngắn. Ô của giây đã qua được dùng lại.

Ví dụ trên Kaggle: P = 3 và mỗi lượt giữ suất khoảng 0,145 s, nên cổng phục vụ khoảng 20,7 lượt/s, và ngân sách là ⌈1,5 × 20,7⌉ = 32 lượt hẹn mỗi giây. Lịch 60 ô chứa được tối đa 60 × 32 = 1 920 lượt hẹn.

Giả sử trong giây thứ 100 có 100 lượt bị từ chối và lịch đang trống:
- 32 lượt đầu nhận `Retry-After: 1`, quay lại ở giây 101.
- 32 lượt tiếp theo nhận `Retry-After: 2`, quay lại ở giây 102.
- 32 lượt tiếp theo nhận `Retry-After: 3`, quay lại ở giây 103.
- 4 lượt cuối nhận `Retry-After: 4`, quay lại ở giây 104.

Sang giây 101, một phần trong 32 người quay lại vào được cổng. Ai bị từ chối lần nữa được ghi vào ô sớm nhất còn chỗ, lúc này là giây 104, ô đang có 4 lượt.

Lúc vắng, ô "1 giây nữa" luôn còn chỗ nên Retry-After là 1. Lúc đông, lịch đầy dần và giờ hẹn lùi xa dần. Máy nhanh hơn thì t̄ nhỏ đi và ngân sách tự tăng, không cần sửa cấu hình. "Thích ứng" nghĩa là như vậy.

Hệ số 1,5 là hẹn dư, giống hãng bay bán vượt số ghế: có người lỡ hẹn, có người đến trễ do cộng thêm thời gian ngẫu nhiên, nên hẹn dư để cổng không trống. Cái giá là khoảng một phần ba số người quay lại bị 503 thêm lần nữa. Ai bị từ chối trước thường được hẹn sớm hơn. Client nên chờ đúng `Retry-After` giây, cộng thêm một khoảng ngẫu nhiên dưới 1 giây. Đặt `max = min` để quay về Retry-After cố định.

Giới hạn của lịch hẹn:
- Khi lịch kín, tức đã có 1 920 lượt hẹn, mọi lượt bị từ chối thêm đều được hẹn 60 s và không ghi vào lịch, nên các lượt này có thể dồn về cùng lúc. Trong S3, đỉnh đo được là 224 yêu cầu/giây, vẫn thấp.
- Lịch không bảo đảm thứ tự tuyệt đối: người mới đến đúng lúc có chỗ trống vẫn vào trước người đang có hẹn.
- Mỗi tiến trình backend có lịch riêng.

### 3.3 Cấu hình

| Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|
| `LOGIN_GATE_ENABLED` | `true` | Tắt thì đăng nhập chạy như bản trước |
| `LOGIN_MAX_CONCURRENT` | `0` | P; 0 nghĩa là số CPU − 1, tối thiểu 1 |
| `LOGIN_MAX_WAITING` | `30` | Q, số lượt được chờ |
| `LOGIN_MAX_WAIT_MS` | `2000` | Thời gian chờ suất tối đa |
| `LOGIN_RETRY_AFTER` | `1` | Retry-After nhỏ nhất (giây) |
| `LOGIN_RETRY_AFTER_MAX` | `60` | Retry-After lớn nhất (giây) |

**Cách chọn Q = 30.** Theo định luật Little, lượt đứng cuối hàng chờ khoảng (P + Q) / μ, trong đó μ là số lượt cổng phục vụ mỗi giây. Q được chọn để thời gian này khoảng 1 s trên máy cá nhân dùng để chạy thử. Máy đó có μ ≈ 44 lượt/s, nên P + Q ≈ 44, tức Q ≈ 30 với P = 3. Khi đó (3 + 30) / 44 ≈ 0,75 s, và lần chạy thử đo được p95 0,78 s. Trên Kaggle μ ≈ 21 lượt/s, nên cùng Q = 30 cho (3 + 30) / 21 ≈ 1,6 s, khớp p95 đo được ở S2 và vẫn dưới ngưỡng p95 < 3 s của `full_scenario.js`.

Q không nên quá nhỏ:
- Hàng chờ là phần đệm. Một lượt xong thì lượt đang chờ vào suất ngay. Không có ai chờ sẵn thì CPU nghỉ cho tới khi có người quay lại, làm mất thông lượng.
- Vài lượt đến cùng một khoảnh khắc sẽ bị 503 dù máy chưa quá tải.

Q cũng không nên quá lớn:
- Thời gian chờ tăng theo Q. Q cỡ vài nghìn thì quay về tình trạng của bản trước: chờ quá 60 s và client hủy.
- Mỗi lượt đang chờ giữ một luồng Tomcat (mặc định tối đa 200 luồng). Với P + Q = 33, đăng nhập giữ tối đa 33 luồng, còn khoảng 167 luồng cho các request khác.

Vì Q đếm theo số lượt, thời gian chờ thực tế phụ thuộc tốc độ máy (mục 7).

### 3.4 Kiểm thử

Toàn bộ 41 kiểm thử đều qua, chạy bằng `./mvnw test` trong container `eclipse-temurin:17-jdk`. Trong đó có 11 kiểm thử mới:

| Lớp kiểm thử | Nội dung |
|---|---|
| `LoginGateTest` (7) | Từ chối ngay khi đầy; người chờ có suất khi được trả, hết 2 s thì bị từ chối; `close` gọi lặp không trả thừa; tắt cổng thì không từ chối; 64 tác vụ trên 16 luồng không bao giờ vượt P; lịch hẹn lấp giây sớm nhất và dời theo thời gian; ngân sách theo thời gian phục vụ đo được |
| `LoginEndpointTest` (3) | 503 không tốn hạn mức đăng nhập; suất được trả sau lỗi 401 và 400; header `Retry-After` có trên 503 `LOGIN_BUSY` |
| `BackendIntegrationTest` (thêm 1 ca) | Trên PostgreSQL thật: giữ hết suất thì nhận 503 kèm `Retry-After: 1`, trả suất thì đăng nhập lại được |

## 4. Phương pháp đo

### 4.1 Máy đo

| Thành phần | Giá trị |
|---|---|
| CPU | Intel Xeon @ 2.20 GHz, 4 vCPU = 2 lõi × 2 luồng, KVM |
| RAM | 31,3 GB |
| Hệ điều hành | Ubuntu 24.04 (image Kaggle) |
| Java | OpenJDK 21.0.12, `-Xmx2g` |
| PostgreSQL | 16.16 (pha 1 là 16.15, do apt cài bản mới nhất) |
| k6 | v0.54.0 |
| Cách dựng | Như notebook pha 1: cài PostgreSQL trong container, tạo vai trò và schema bằng `docker/initdb`, nạp `seed_dev.sql`; giới hạn tốc độ nâng lên 100 000 000 để đo ứng dụng |
| Dữ liệu | 10 000 sinh viên `SV00001`–`SV10000`, cùng mật khẩu, băm BCrypt cost 10 |

Backend, PostgreSQL và k6 chạy chung một máy, giống pha 1. CPU mà k6 dùng cũng lấy từ 4 vCPU này, nên được ghi lại riêng trong các bảng.

### 4.2 Các phiên bản được đo

| Tên | Mã nguồn | Khác biệt |
|---|---|---|
| Trước | `11bbb13` | Đăng nhập chạy thẳng trên luồng Tomcat |
| Sau (P = 3) | `a393f86` | Mặc định: P = CPU − 1 = 3, Q = 30, Retry-After thích ứng 1–60 s |
| Sau, P = 4 | `a393f86` | `LOGIN_MAX_CONCURRENT=4` |
| Sau, P = 2 | `a393f86` | `LOGIN_MAX_CONCURRENT=2` (chỉ đo S2) |
| Sau, Retry-After cố định 1 s | `a393f86` | `LOGIN_RETRY_AFTER_MAX=1` (chỉ đo S3) |

### 4.3 Kịch bản

| Mã | Script | Mô tả | Phiên bản |
|---|---|---|---|
| S2 | `load/k6/login_capacity.js` | Tải đến cố định 20, 40, 60, 80, 100 lượt/giây, mỗi mức 60 s, mỗi lượt gửi đúng một `POST /auth/login` với mã sinh viên khác nhau, không thử lại | Trước, P = 3, P = 4, P = 2 |
| S3 | `load/k6/login_storm.js` | 10 000 sinh viên khác nhau đến đều trong 100 s (100 người/giây). Mỗi người thử lại tới khi có token: gặp 503 thì chờ `Retry-After` cộng ngẫu nhiên dưới 1 s; quá hạn 60 s hoặc lỗi khác thì chờ 1–2 s. Bỏ cuộc 600 s sau lần gửi đầu | Trước, P = 3, P = 4, Retry-After 1 s |
| S1 | `load/k6/full_scenario.js` (giữ nguyên như pha 1) | Mỗi vòng: đăng nhập lại để lấy JWT mới (không dùng lại token của vòng trước), xem đợt, xem lớp, đăng ký, hủy. Đăng nhập lỗi, kể cả 503, thì nghỉ 1 s rồi sang vòng mới mà không đăng ký. 100, 300, 500, 1000 VU, mỗi mức 2 phút. Sau mỗi mức chạy `docker/verify/invariants.sql` | Trước, P = 3 |
| Profile | JFR `settings=profile` | Bật trong lúc chạy S1 ở 500 VU | Trước, P = 3 |
| BCrypt | `load/phase2/BcryptBench.java` | Mục 2.1 | |

### 4.4 Quy trình

- Mỗi kịch bản chạy 2 lần. Lần 2 đổi thứ tự phiên bản, để thứ tự không thiên vị bên nào.
- Mỗi phiên bản trong mỗi lần đo chạy trên một backend vừa khởi động, được làm nóng 20 s ở 10 lượt/s. Sau mỗi mức tải, bộ chạy chờ CPU của Java xuống dưới 10 % rồi mới sang mức sau; thời gian chờ này được ghi thành cột "dư sau tải".
- Một luồng nền ghi CPU và bộ nhớ của Java, PostgreSQL và k6 mỗi giây.
- Số lượt 200 phía máy chủ được đếm từ log truy cập của ứng dụng.

### 4.5 Hai điểm cần lưu ý khi đọc số

1. **Thông lượng S2 của bản trước trong `kaggle-summary.md` bị thổi phồng.** Bộ chạy lấy tổng số lượt 200 chia cho 60 s. Nhưng bản trước còn trả lời thêm 14–48 s sau khi ngừng gửi. Báo cáo này tính lại từ dữ liệu thô, chỉ đếm lượt 200 **hoàn tất trong 60 s có tải** (`data/phan-tich-lai-tu-so-lieu-tho.txt`). Bộ chạy đã được sửa cho các lần đo sau.
2. **Ở S2, k6 bỏ bớt lượt đến của bản trước.** Bản trước giữ mỗi lượt hàng chục giây, và k6 không tạo kịp người dùng ảo giữa chừng. Kết quả là k6 bỏ trung bình 488, 1 301, 2 253 và 3 193 lượt ở các mức 40, 60, 80 và 100 lượt/s (ở mức 100 là 53 %). Tải thật mà bản trước nhận được vì thế **nhẹ hơn danh nghĩa**, nên độ trễ của nó trong S2 là con số lạc quan. `login_capacity.js` đã được sửa để tạo sẵn đủ người dùng ảo. Bản sau không bị bỏ lượt nào, vì phần vượt được trả 503 ngay.

## 5. Kết quả

### 5.1 S2: sức chứa đăng nhập

![S2: thông lượng và độ trễ đăng nhập theo tải đến](assets/phase-2-login/s2-suc-chua-dang-nhap.png)

| Phiên bản | Đến (lượt/s) | Thành công (lượt/s) | p95 lượt thành công | Bị 503 | CPU Java |
|---|---:|---:|---:|---:|---:|
| Trước | 20 | 19,8 | 156 ms | 0 % | 289 % |
| Trước | 40 | 24,1 | 16,4 s | 0 % | 383 % |
| Trước | 60 | 24,2 | 30,1 s | 0 % | 384 % |
| Trước | 80 | 24,3 | 38,6 s | 0 % | 385 % |
| Trước | 100 | 24,3 | 47,6 s | 0 % | 384 % |
| Sau, P = 3 | 20 | 19,9 | 155 ms | 0 % | 286 % |
| Sau, P = 3 | 40 | 20,8 | 1,60 s | 46 % | 309 % |
| Sau, P = 3 | 60 | 20,7 | 1,62 s | 64 % | 311 % |
| Sau, P = 3 | 80 | 20,8 | 1,62 s | 73 % | 303 % |
| Sau, P = 3 | 100 | 20,7 | 1,63 s | 79 % | 299 % |
| Sau, P = 4 | 20 | 19,8 | 154 ms | 0 % | 289 % |
| Sau, P = 4 | 40 | 24,9 | 1,45 s | 36 % | 382 % |
| Sau, P = 4 | 60 | 24,8 | 1,47 s | 57 % | 380 % |
| Sau, P = 4 | 80 | 25,1 | 1,45 s | 68 % | 380 % |
| Sau, P = 4 | 100 | 24,9 | 1,46 s | 74 % | 374 % |
| Sau, P = 2 | 20 | 15,4 | 2,07 s | 20 % | 210 % |
| Sau, P = 2 | 40 | 15,4 | 2,09 s | 60 % | 216 % |
| Sau, P = 2 | 60 | 15,3 | 2,11 s | 73 % | 218 % |
| Sau, P = 2 | 80 | 15,3 | 2,11 s | 80 % | 211 % |
| Sau, P = 2 | 100 | 15,3 | 2,11 s | 84 % | 210 % |

Không phiên bản nào có lượt hỏng (hết hạn hoặc lỗi 5xx khác 503).

Nhận xét:
- **Dưới sức chứa (20 lượt/s), mọi phiên bản như nhau.** p95 khoảng 155 ms, tức đúng một lần BCrypt cộng phần việc khác. Cổng không làm chậm lúc vắng.
- **Quá sức chứa, bản trước nhận hết rồi xếp hàng.** p95 tăng gần tuyến tính theo tải, từ 16 s đến 48 s, dù k6 đã bỏ bớt lượt đến. Thông lượng thật dừng ở 24,3 lượt/s, khoảng 92 % trần BCrypt 26,5.
- **Bản sau giữ độ trễ có trần ở mọi mức tải.** p95 nằm trong 1,45–1,63 s. Phần vượt được trả 503 trong vài mili giây.
- **P quyết định thông lượng.** P = 3 đạt 20,7 lượt/s, ít hơn bản trước 15 %. P = 4 đạt 24,9 lượt/s, ngang bản trước. P = 2 đạt 15,3 lượt/s. Kết quả khớp với BcryptBench (mục 2.1): luồng phần cứng thứ 3 và thứ 4 vẫn thêm thông lượng trên máy 2 lõi × 2 luồng.
- **p95 khoảng 1,5 s là do Q = 30.** 30 lượt chờ chia cho khoảng 21 lượt/s là khoảng 1,4 s xếp hàng. Q nhỏ hơn thì p95 thấp hơn nhưng 503 nhiều hơn (mục 7).

### 5.2 S3: bão đăng nhập 10 000 sinh viên

![S3: số sinh viên đã có token theo thời gian](assets/phase-2-login/s3-tien-do-co-token.png)

Cách đọc bảng:
- "Thời gian chờ token" tính riêng cho từng sinh viên, từ lần gửi đầu tiên đến khi nhận token, gồm cả các lần bị 503 và thời gian chờ giữa các lần. Nó khác thời gian phản hồi một lần gửi ở mục 5.1.
- "Người cuối cùng có token sau" tính theo đồng hồ chung của bài đo, từ lúc sinh viên đầu tiên gửi.
- "Bỏ cuộc" là luật của kịch bản: 600 s sau lần gửi đầu mà chưa có token thì k6 ngừng thử cho sinh viên đó.

| | Trước | Sau, P = 3 | Sau, P = 4 | Sau, Retry-After cố định 1 s |
|---|---:|---:|---:|---:|
| Có token | 1 840 (18 %) | **10 000** | **10 000** | 6 281 (63 %) |
| Hết 600 s chưa có token (bỏ cuộc) | 8 143 | 0 | 0 | 3 704 |
| Người cuối cùng có token sau | không bao giờ | 481 s | 406 s | không bao giờ |
| 95 % sinh viên có token sau | không bao giờ | 458 s | 387 s | không bao giờ |
| Thời gian chờ token, p50 | 32,5 s (\*) | 183 s | 179 s | 323 s (\*) |
| Thời gian chờ token, p95 | 57,3 s (\*) | 409 s | 342 s | 596 s (\*) |
| Số lần gửi trung bình mỗi người | 9,8 | 4,4 | 4,0 | 172 |
| Yêu cầu máy chủ nhận mỗi giây, trung bình / đỉnh | 129 / 753 | 92 / 224 | 97 / 236 | 2 453 / 7 143 |
| Lượt máy chủ trả 200 (đã chạy BCrypt) | 26 560 | 10 000 | 10 000 | 6 281 |
| Trong đó ứng dụng đã hủy lần gửi trước khi nhận, tức làm phí | **24 720 (93 %)** | 0 | 0 | 0 |
| Thời gian máy chủ xử lý một lượt thành công, p95 (\*\*) | 9,8 s | 1,7 s | 1,7 s | 2,5 s |
| Máy chủ còn băm tiếp sau khi k6 dừng | 99–266 s | 0 | 0 | 0 |
| CPU Java / k6 | 380 % / 12 % | 302 % / 17 % | 372 % / 17 % | 229 % / 147 % |

(\*) Chỉ tính người có token. Ở bản trước, 82 % số người không bao giờ có token, nên 32,5 s là thời gian chờ của nhóm may mắn. Thời gian này cũng không thể vượt 60 s, vì lần gửi nào chờ quá 60 s đều bị k6 hủy.

(\*\*) Lấy từ log của ứng dụng: tính từ lúc một luồng của Tomcat bắt đầu xử lý lần gửi đến lúc trả lời. Ở bản trước, phần lớn thời gian chờ nằm trong hàng kết nối trước đó, nên log ứng dụng không thấy.

Nhận xét:
- **Bản trước sụp đổ do nghẽn đúng như mục 2.3.**
  - 1 840 token được cấp trong 80 giây đầu, và **tất cả** thuộc về những lần gửi trong 20 giây đầu. Mọi lần gửi sau giây thứ 20 đều hết 60 s mà chưa được trả lời (bảng dưới).
  - Sau đó **không cấp thêm token nào trong hơn 10 phút**, dù CPU Java luôn ở 380 %. Hàng đợi khi ấy đã dài hơn 60 s, nên mỗi lượt máy chủ làm xong đều thuộc về một client đã hết hạn chờ.
  - Máy chủ chạy BCrypt 26 560 lần nhưng chỉ 1 840 lần có ích. Đối chiếu hai sổ ghi độc lập: log của máy chủ đếm 26 560 lần trả 200, còn k6 chỉ nhận được 1 840 lần. Các lần còn lại, k6 đã hủy vì chờ quá 60 s.
  - Mốc 20 giây khớp với lý thuyết:
    - Mỗi giây có 100 lượt đến nhưng máy chỉ xong khoảng 26, nên hàng tồn tăng khoảng 74 lượt mỗi giây.
    - Máy xử lý theo thứ tự đến. Muốn chờ quá 60 s thì phía trước phải có hơn 60 × 26 ≈ 1 560 lượt.
    - Hàng tồn đạt mức đó sau khoảng 1 560 / 74 ≈ 21 s.
    - Dữ liệu thô cho thấy: lần gửi có token muộn nhất ở giây 19,8–19,9; ở giây 20 có khoảng 1 700 lượt đã gửi mà chưa xong; mỗi giây đến muộn hơn thì phải chờ thêm khoảng 3 s (lý thuyết: 74 / 26 ≈ 2,85 s).

    | Gửi trong khoảng | Có token (lần đo 1 / lần đo 2) | Thời gian chờ trung bình của lượt có token |
    |---|---|---|
    | giây 0–5 | 100 % / 100 % | 12 s / 14 s |
    | giây 5–10 | 100 % / 100 % | 27 s / 27 s |
    | giây 10–15 | 100 % / 100 % | 42 s / 41 s |
    | giây 15–20 | 65 % / 82 % | 54 s / 55 s |
    | từ giây 20 trở đi | 0 % / 0 % | — |

    Ngay cả người gửi trong 5 giây đầu cũng chờ 12–14 s. Lý do: 200 luồng Tomcat cùng chia CPU, nên mỗi lần kiểm mật khẩu bị kéo dài ra nhiều giây.
  - Sau khi k6 dừng, máy chủ còn băm tiếp 99–266 s cho các yêu cầu không còn ai nhận.
- **Bản sau phục vụ hết mọi người, đều đặn.**
  - P = 3: khoảng 20,8 token/giây, đường thẳng từ đầu đến cuối.
  - P = 4: khoảng 24,6 token/giây, tức **93 % trần lý thuyết** (10 000 / 26,3 = 380 s).
  - Không có lượt nào bị làm phí. Mỗi sinh viên chỉ gửi trung bình 4–4,4 lần.
- **Retry-After thích ứng là cần thiết.** Cùng vách ngăn nhưng hẹn cố định 1 s:
  - Số yêu cầu mỗi giây tăng 26 lần (trung bình 2 453, đỉnh 7 143).
  - Mỗi sinh viên gửi trung bình 172 lần.
  - k6 tốn 147 % CPU và 6,9 GB RAM. Java chỉ còn 229 % CPU cho BCrypt.
  - Chỉ 63 % sinh viên có token trong 10 phút.

  Trên máy thật, client nằm ở máy sinh viên, nên phần CPU của k6 không lấy từ máy chủ. Nhưng máy chủ vẫn phải nhận và trả hàng nghìn 503 mỗi giây.
- **Thời gian chờ của bản sau dài vì phần cứng, không phải vì cổng.** 10 000 lần BCrypt trên máy này cần ít nhất 380 s. Ai đến cuối phải chờ khoảng chừng đó, dù xếp hàng theo cách nào. Muốn nhanh hơn thì phải thêm CPU hoặc thêm máy (mục 7).

### 5.3 S1: kịch bản pha 1 (`full_scenario.js`)

![S1: độ trễ đăng ký, đăng nhập và thông lượng đăng ký theo số VU](assets/phase-2-login/s1-kich-ban-pha-1.png)

p95 của lượt thành công, tính riêng từng endpoint từ dữ liệu thô (ms):

| VU | Phiên bản | Đăng nhập | Xem lớp `GET /sections` | Xem đợt `GET /registration` | Đăng ký `POST /enrollments` | Hủy `DELETE /enrollments/{id}` |
|---:|---|---:|---:|---:|---:|---:|
| 100 | Trước | 2 708 | 81 | 77 | 197 | 149 |
| 100 | Sau | 1 790 | 8 | 7 | 22 | 17 |
| 300 | Trước | 9 974 | 1 428 | 1 959 | 1 687 | 1 526 |
| 300 | Sau | 1 789 | 6 | 5 | 18 | 15 |
| 500 | Trước | 12 557 | 3 499 | 3 425 | 3 986 | 3 787 |
| 500 | Sau | 1 870 | 7 | 6 | 22 | 17 |
| 1000 | Trước | 19 950 | 10 539 | 11 530 | 10 670 | 11 275 |
| 1000 | Sau | 2 144 | 12 | 12 | 30 | 28 |

Thông lượng, lỗi và tài nguyên:

| VU | Phiên bản | Đăng ký thành công/s | 503 `LOGIN_BUSY`/s | Lỗi thật (2 lần) | Bất biến | CPU Java / k6 |
|---:|---|---:|---:|---|---|---:|
| 100 | Trước | 19,5 | 0 | 0 | PASS | 327 % / 9 % |
| 100 | Sau | 17,6 (−10 %) | 16 | 0 | PASS | 294 % / 13 % |
| 300 | Trước | 22,6 | 0 | 1 lỗi 503 hết kết nối DB | PASS | 344 % / 9 % |
| 300 | Sau | 19,1 (−15 %) | 158 | 0 | PASS | 295 % / 27 % |
| 500 | Trước | 23,2 | 0 | 6 lỗi 503 hết kết nối DB | PASS | 349 % / 9 % |
| 500 | Sau | 18,7 (−19 %) | 308 | 0 | PASS | 293 % / 40 % |
| 1000 | Trước | 22,0 | 0 | 23 lỗi 503 và 8 lỗi 500, đều do chờ kết nối DB quá 5 s | PASS | 359 % / 10 % |
| 1000 | Sau | 17,1 (−22 %) | 680 | 0 | PASS | 283 % / 67 % |

Cả 16 lần chạy S1 đều đạt 7 bất biến của `invariants.sql`: không đăng ký trùng, không vượt sĩ số, `enrolled_count` khớp số lượt đăng ký.

Nhận xét:
- **Các request không phải đăng nhập được bảo vệ.** Ở 1000 VU, p95 của đăng ký giảm từ 10,7 s xuống 30 ms, tức **khoảng 350 lần**. Xem lớp giảm từ 10,5 s xuống 12 ms. Lý do: các request này không còn phải tranh CPU với 200 luồng BCrypt.
- **Đăng nhập thành công có trần khoảng 1,8–2,1 s ở mọi mức VU**, so với 2,7–20 s ở bản trước.
- **Hết lỗi do cạn kết nối cơ sở dữ liệu.** Bản trước ở 500–1000 VU có lỗi `CannotGetJdbcConnectionException` và `CannotCreateTransactionException`, vì luồng giữ kết nối bị đói CPU. Bản sau không có lỗi nào.
- **Thông lượng đăng ký trong S1 thực chất là thông lượng đăng nhập.** Kịch bản bắt đăng nhập lại ở mỗi vòng và chỉ đăng ký khi đăng nhập thành công. Số liệu khớp đúng như vậy:
  - Ở bản sau, số lượt đăng ký thành công mỗi giây **bằng đúng** số lượt đăng nhập thành công mỗi giây ở cả 4 mức VU (17,6; 19,1; 18,7; 17,1).
  - Ở bản trước, hai số gần bằng nhau. Ví dụ ở 1000 VU: 23,6 lượt đăng nhập so với 22,0 lượt đăng ký mỗi giây. Phần chênh gồm những vòng đã đăng nhập nhưng bị cắt khi kịch bản giảm VU, vì lúc đó mỗi request chậm hàng chục giây, cộng thêm vài lỗi 500/503.
  - Như vậy, mức giảm 10–22 % là mức giảm thông lượng đăng nhập. Bản thân `POST /enrollments` không chậm đi mà nhanh hơn khoảng 350 lần (mục 6).
- Cột "p95 tất cả request" trong `kaggle-summary.md` của bản sau chỉ còn 24–34 ms ở 500–1000 VU. Đó là vì phần lớn request là 503 rất nhanh, **không** có nghĩa đăng nhập nhanh. Báo cáo này dùng p95 theo từng endpoint ở trên.

## 6. Được gì, mất gì

**Được**
1. **Độ trễ có trần và dự đoán được.** Lượt đăng nhập thành công luôn khoảng 1,5–2,1 s, thay vì tăng tuyến tính theo tải tới 20–48 s.
2. **Cô lập lỗi.** Đăng nhập quá tải không còn kéo chậm hay làm lỗi đăng ký học phần. Ở 1000 VU, p95 đăng ký chỉ 30 ms và không có lỗi 500/503 nào.
3. **Không sụp đổ khi bão đăng nhập.** 100 % sinh viên có token, so với 18 %. Không có lượt nào bị làm phí, so với 93 %.
4. **Thông báo rõ ràng cho client.** 503 `LOGIN_BUSY` kèm `Retry-After` cho biết khi nào nên quay lại, thay vì để client treo 60 s rồi tự hủy.

**Mất**
1. **Thông lượng đăng nhập khi P = 3 thấp hơn khoảng 15 %** (S2: 20,7 so với 24,3 lượt/s). Lý do: một luồng phần cứng được chừa ra. Trên máy 2 lõi × 2 luồng này, luồng đó vẫn thêm khoảng 25 % thông lượng BCrypt (từ 21,0 lên 26,5 lượt/s ở mục 2.1). Với P = 4, thông lượng ngang bản trước.
2. **Thông lượng nghiệp vụ của kịch bản pha 1 giảm 10–22 %.** `full_scenario.js` bắt đăng nhập lại và cấp JWT mới ở mỗi vòng, nên mỗi lượt đăng ký phải kèm một lần BCrypt. Thông lượng đăng ký vì thế bị trần đăng nhập chặn (mục 5.3). Mức giảm đến từ hai nguồn:
   - P = 3 chừa ra một luồng phần cứng, như ở mục (1).
   - Kịch bản **không chờ `Retry-After`**. Gặp 503, VU nghỉ cố định 1 s rồi chạy vòng mới và đăng nhập lại. Ở 1000 VU, máy chủ nhận khoảng 680 lượt 503 mỗi giây. k6 chạy trên cùng máy nên tốn 67 % CPU của máy, và Java cũng tốn CPU để trả 503.

   Sinh viên thật đăng nhập một lần rồi dùng token trong 60 phút. Client làm theo `Retry-After` cũng không tạo ra tải này. Cả hai trường hợp đều chưa được đo (mục 7).
3. **Người bị 503 phải thử lại.** Trong bão, mỗi người gửi trung bình khoảng 4 lần. Chưa có hàng đợi công bằng tuyệt đối: lịch hẹn ưu tiên người bị từ chối trước, nhưng người mới đến vẫn có thể chen vào suất trống.

**Chọn P.** Trên máy Kaggle này, P = 4 cho thông lượng đăng nhập ngang bản trước và bão xong nhanh nhất (406 s so với 481 s), trong khi vẫn giữ được trần độ trễ. P = CPU − 1 là mặc định an toàn khi có nhiều loại request chạy cùng lúc. Nên chốt P sau khi đo kịch bản pha 1 với P = 4 (mục 7). P chỉnh được bằng `LOGIN_MAX_CONCURRENT`, không cần sửa mã.

## 7. Hạn chế và việc nên làm tiếp

| Hạn chế | Ảnh hưởng | Đề xuất |
|---|---|---|
| S1 chưa đo với P = 4 | Chưa biết p95 đăng ký khi đăng nhập chiếm đủ 4 vCPU | Chạy lại S1 với `LOGIN_MAX_CONCURRENT=4` |
| `full_scenario.js` đăng nhập lại ở mỗi vòng dù JWT còn hạn 60 phút, và không chờ `Retry-After` | S1 thành một trận bão đăng nhập kéo dài. Thông lượng đăng ký bị trần đăng nhập chặn, nên thông lượng nghiệp vụ của bản sau bị đánh giá thấp | Thêm biến thể: mỗi VU đăng nhập một lần, dùng lại token tới khi hết hạn hoặc gặp 401; gặp 503 thì chờ `Retry-After` |
| Q là số lượt cố định (30) | Trên máy chậm, 30 lượt chờ thành 1,4 s xếp hàng | Tính Q theo thời gian chờ mục tiêu: Q ≈ μ × 0,5 s |
| k6 bỏ lượt đến của bản trước ở S2 | Độ trễ của bản trước trong S2 thực ra còn tệ hơn | Đã sửa `login_capacity.js` (tạo sẵn đủ VU) cho lần đo sau |
| Thời gian chờ token của bản trước (S3) chỉ tính người thành công | p50/p95 của bản trước trông tốt hơn thực tế | Đọc kèm tỷ lệ có token (18 %) |
| Một máy chung cho backend, PostgreSQL và k6 | CPU của k6 lấy từ máy chủ, nhất là khi client gửi lại dày | Giữ như pha 1 để so sánh được; triển khai thật thì tách client |
| `MemoryRateLimiter` giữ tối đa 20 000 khóa, lưu trong bộ nhớ của một tiến trình | Hơn 20 000 mã khác nhau trong một phút thì mã mới bị 429; chạy nhiều tiến trình thì mỗi tiến trình đếm riêng | Ngoài phạm vi đăng nhập của đợt này; ghi lại cho pha sau |
| Không xếp hàng công bằng tuyệt đối giữa các lần thử lại | Người kém may có thể bị 503 nhiều lần hơn người khác | Phòng chờ ảo có vé số thứ tự (ticket) nếu cần công bằng tuyệt đối |
| Trần phần cứng: 26 lượt/s trên 4 vCPU Kaggle | 10 000 sinh viên cần ít nhất 380 s | Thêm CPU hoặc chạy nhiều bản backend sau bộ cân bằng tải; mỗi bản có cổng riêng |
| Số đo tuyệt đối phụ thuộc máy | CPU Kaggle chậm hơn laptop Ryzen 5700X khoảng 2,4 lần mỗi lõi (124,6 so với 51,7 ms mỗi lần BCrypt) | So sánh theo tỷ lệ giữa các phiên bản trên cùng máy, cùng lần chạy |

So với pha 1: số đo của pha 1 lấy ở commit `8ae5d7e`, trước nhiều lần tái cấu trúc. Báo cáo này đo lại bản trước (`11bbb13`) trong cùng phiên Kaggle với bản sau, theo yêu cầu trong `docs/phase-2-scope.md`. Hai báo cáo không nên so số trực tiếp với nhau.

## 8. Cách chạy lại

1. Mở `load/notebooks/loadtest_login_kaggle.ipynb` trên Kaggle: Accelerator None (CPU), Internet On.
2. Ô đầu tiên có các tham số `REPO_URL`, `NEW_REF` (bản sau) và `BASE_REF` (bản trước). Đặt `QUICK = True` để chạy thử khoảng 15 phút.
3. Chọn **Save Version → Save & Run All (Commit)**. Bản đầy đủ chạy khoảng 3 giờ 15 phút.
4. Tab Output có `login_results.zip`, gồm tóm tắt, CSV, biểu đồ và log ứng dụng, và `login_raw.zip`, gồm CSV thô của k6 và bản ghi JFR.

Để chạy từng bước, trong Python gọi `login_bench.install_tools`, `prepare_sources`, `setup_db`, `bcrypt_bench`, `profile`, `scenario_s2`, `scenario_s3`, `scenario_s1` rồi `report`.

Số liệu của lần đo này nằm trong `docs/assets/phase-2-login/data/`:
- `kaggle-summary.md`: bảng do notebook sinh ra. Cột thông lượng S2 của bản trước bị thổi phồng, xem mục 4.5.
- `s1_phase1_scenario.csv`, `s2_login_capacity.csv`, `s3_login_storm.csv`, `s3_timelines.json`: số liệu theo từng lần chạy.
- `bcrypt_bench.json`, `profile.json`, `meta.json`, `lscpu.txt`: BCrypt, JFR, cấu hình và phần cứng.
- `phan-tich-lai-tu-so-lieu-tho.txt`: thông lượng S2 tính lại, p95 theo endpoint của S1, tiến độ và số yêu cầu mỗi giây của S3.

Dữ liệu thô (khoảng 340 MB) không đưa vào repo; nó nằm trong Output của notebook Kaggle.
