# Thử tải bằng k6

Thư mục chứa kịch bản k6, script kiểm thử đồng thời và script kiểm tra bất biến dữ liệu sau tải.

| Đường dẫn | Nội dung |
| --- | --- |
| `k6/login.js` | Chỉ đo đăng nhập |
| `k6/full_scenario.js` | Luồng đầy đủ: đăng nhập, xem đợt, xem lớp, đăng ký, hủy |
| `k6/login_capacity.js` | Pha 2: sức chứa đăng nhập, tải đến cố định `RATE` lượt/giây, mỗi lượt gửi một lần |
| `k6/login_storm.js` | Pha 2: `STUDENTS` sinh viên khác nhau đăng nhập, thử lại theo `Retry-After` tới khi có token |
| `k6/accounts.json` | Danh sách tài khoản sinh viên dùng khi phát tải |
| `scripts/concurrent_test.sh` | Nhiều request cùng đăng ký một lớp |
| `scripts/run_invariants.sh` | Chạy `docker/verify/invariants.sql` |
| `notebooks/` | Notebook chạy toàn bộ trên Kaggle hoặc Colab |
| `notebooks/loadtest_login_kaggle.ipynb`, `phase2/` | Pha 2: đo trước và sau cải tiến đăng nhập trên Kaggle (`phase2/login_bench.py`, `phase2/BcryptBench.java`) |

Nhóm dùng k6 vì kịch bản viết bằng JavaScript, máy phát tải tốn ít tài nguyên hơn JMeter và có sẵn ramping VU.

## Kịch bản pha 2

Xem [kết quả và cách tái lập](../docs/phase-2-performance.md). Mặc định mỗi VU dùng một tài khoản riêng và đăng nhập một lần. Các chế độ dùng chung `full_scenario.js` và biến `MODE`.

| MODE | Hành vi |
|---|---|
| full | Xem đợt, xem lớp, đăng ký và hủy nếu thành công |
| login | Chỉ đăng nhập |
| read | Đọc đợt, danh sách lớp, hồ sơ và lịch sử đăng ký |
| single / distributed | Một lớp cố định cho mỗi VU / đổi lớp sau mỗi vòng |
| hot / replay | Tranh lớp 1 / gửi lại cùng payload và key, kiểm tra header và response |
| batch | Chạy `load/scripts/batch_fixture.sql` trên DB thử nghiệm sau seed, chọn `BATCH_SIZE=3`, `5` hoặc `10` |
| queue | Chỉ dùng với prototype variant4, đo đến khi có kết quả cuối cùng |
| d6 | 10.000 tài khoản, một lượt mỗi VU, năm HTTP request kể cả đăng nhập. Nếu đăng ký thất bại, đọc lịch sử thay cho hủy. Kiểm tra số request và iteration thực tế |

Dùng `TOKENS` trỏ đến file JSON cục bộ gồm các chuỗi JWT theo thứ tự tài khoản để bỏ phần đăng nhập khỏi phép đo đăng ký. Không commit token. Với D6, seed trước 10.000 sinh viên và cấp đủ tài nguyên cho máy phát tải. Dùng DB tạm biệt lập, đặt giới hạn request phù hợp với máy phát tải và ghi lại giới hạn trong báo cáo. Kịch bản mặc định tăng 30 giây, giữ 60 giây và giảm 30 giây, có thể đổi bằng `RAMP` và `HOLD`.

## Chuẩn bị

Cài k6 trên Windows:

```powershell
winget install k6 --source winget
```

Trên Ubuntu/Debian:

```bash
sudo gpg --no-default-keyring --keyring /usr/share/keyrings/k6-archive-keyring.gpg --keyserver hkp://keyserver.ubuntu.com:80 --recv-keys C5AD17C747E3415A3642D57D77C6C491D6AC1D69
echo "deb [signed-by=/usr/share/keyrings/k6-archive-keyring.gpg] https://dl.k6.io/deb stable main" | sudo tee /etc/apt/sources.list.d/k6.list
sudo apt-get update && sudo apt-get install k6
```

Nạp dữ liệu mẫu trên máy chạy PostgreSQL:

```bash
docker compose up -d postgres
docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v pw='password123' -v students=1000 -v period_status=OPEN -f - < docker/seed/seed_dev.sql
```

Mật khẩu `password123` chỉ dùng cho môi trường thử; `STUDENT_PASSWORD` ở các lệnh dưới phải trùng với giá trị này.

## Chạy

Đo riêng đăng nhập (bcrypt và phát JWT):

```bash
k6 run -e BASE_URL=http://localhost:8080/api/v1 -e STUDENT_PASSWORD=password123 \
  -e VUS=100 -e TOTAL_REQUESTS=1000 load/k6/login.js
```

Luồng đầy đủ với 1000 VU (tăng trong 30 giây, giữ 60 giây, giảm trong 30 giây):

```bash
k6 run -e BASE_URL=http://localhost:8080/api/v1 -e STUDENT_PASSWORD=password123 -e VUS=1000 \
  --out json=load/results/result_$(date +%Y%m%d_%H%M%S).json \
  load/k6/full_scenario.js
```

Chia tải cho hai máy client qua Tailscale, mỗi máy 500 tài khoản. Máy 1 dùng SV00001 đến SV00500:

```bash
k6 run -e BASE_URL=http://<tailscale-ip-backend>:8080/api/v1 -e STUDENT_PASSWORD=password123 \
  -e VUS=500 -e ACCOUNT_OFFSET=0 -e ACCOUNT_LIMIT=500 load/k6/full_scenario.js
```

Máy 2 dùng SV00501 đến SV01000:

```bash
k6 run -e BASE_URL=http://<tailscale-ip-backend>:8080/api/v1 -e STUDENT_PASSWORD=password123 \
  -e VUS=500 -e ACCOUNT_OFFSET=500 -e ACCOUNT_LIMIT=500 load/k6/full_scenario.js
```

## Kiểm tra bất biến sau tải

```bash
bash load/scripts/run_invariants.sh
```

Mọi truy vấn trong `invariants.sql` phải trả 0 dòng.
