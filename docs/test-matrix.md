# Ma trận kiểm thử

Các ca kiểm thử thủ công cho luồng nghiệp vụ chính, chạy bằng `curl` trên DB vừa seed từ `docker/seed/seed_dev.sql`. Số id lớp dưới đây lấy theo seed đó.

## Chuẩn bị

```bash
docker compose up -d
docker compose exec -T postgres psql -U dkhp_app -d dkhp -v pw="$DEV_PASSWORD" -f - < docker/seed/seed_dev.sql
export BASE_URL="http://localhost:8080/api/v1"
```

`DEV_PASSWORD` là mật khẩu đã truyền vào `-v pw=` khi seed. Hai hàm hỗ trợ lấy JWT và gửi đăng ký:

```bash
login() {
  curl -s -X POST "$BASE_URL/auth/login" -H "Content-Type: application/json" \
    -d "{\"code\":\"$1\",\"password\":\"$DEV_PASSWORD\"}" | jq -r '.accessToken'
}
enroll() {  # enroll <jwt> <idempotency-key> <json-array>
  curl -s -i -X POST "$BASE_URL/enrollments" -H "Authorization: Bearer $1" \
    -H "Content-Type: application/json" -H "Idempotency-Key: $2" -d "{\"sectionIds\":$3}"
}
export JWT=$(login SV00001)
```

Mọi lỗi có dạng `{"code":"...","message":"...","details":...}`.

## Danh sách ca kiểm thử

| Mã | Nội dung | Điều kiện | Kết quả mong đợi |
| --- | --- | --- | --- |
| TC01 | Sinh viên đăng nhập | Đợt `OPEN`, đang trong giờ đăng nhập | 200, có `accessToken`, `tokenType` = `Bearer`, `expiresIn` = 3600 |
| TC02 | Sinh viên đăng nhập ngoài giờ | `login_opens_at` đặt ở tương lai | 403 `LOGIN_NOT_OPEN` |
| TC03 | Admin đăng nhập khi đợt đang mở | Đợt `OPEN`, trong `[opensAt, closesAt)` | 403 `ADMIN_LOGIN_LOCKED` |
| TC04 | Đăng ký một lớp | SV00001 chưa đăng ký gì, lớp 1 còn chỗ | 201, `items[0].sectionId` = 1, header `X-Idempotent-Replay: false` |
| TC05 | Lớp đầy | SV00002 và SV00003 đã đăng ký lớp 11 (sĩ số 2) | 409 `SECTION_FULL` |
| TC06 | Đăng ký lại lớp đã có | Sau TC04, gửi lớp 1 với key mới | 409 `SECTION_ALREADY_ENROLLED` |
| TC07 | Lớp khác cùng học phần | Sau TC04, gửi lớp 2 (cũng INT3001) | 409 `COURSE_ALREADY_ENROLLED` |
| TC08 | Trùng ca | Sau TC04, gửi lớp 13 (cùng ca T2 ca 1, T4 ca 1 với lớp 1) | 422 `SESSION_CONFLICT` |
| TC09 | Vượt tín chỉ | SV00004 gửi một lần các lớp 1, 3, 5, 6, 7, 9, 18 (22 tín chỉ, hạn mức 20) | 422 `CREDIT_LIMIT_EXCEEDED`, không lớp nào được ghi |
| TC10 | Gửi lại cùng key, cùng body | Gửi hai lần cùng key | Lần hai 201, body giống lần một, có `X-Idempotent-Replay: true` |
| TC11 | Cùng key, khác body | Dùng lại key của TC10 với lớp khác | 409 `IDEMPOTENCY_KEY_REUSED` |
| TC12 | Hủy đăng ký | `ENROLL_ID` lấy từ TC04 | 204, `enrolledCount` của lớp 1 giảm 1 |
| TC13 | Nhiều người tranh cùng lớp | Lớp 11 còn đúng 1 chỗ, chạy `load/scripts/concurrent_test.sh` | Không vượt sĩ số, không lượt trùng, bất biến PASS |
| TC14 | Hủy lần hai | Sau TC12 | 404 `ENROLLMENT_NOT_FOUND` |

## Lệnh chạy

TC01:

```bash
curl -s -X POST "$BASE_URL/auth/login" -H "Content-Type: application/json" \
  -d "{\"code\":\"SV00001\",\"password\":\"$DEV_PASSWORD\"}" | jq .
```

TC02: dời giờ mở đăng nhập sang ngày hôm sau, chạy lại lệnh TC01, sau đó khôi phục giá trị cũ. Ràng buộc `chk_period_validity` yêu cầu `login_opens_at <= opens_at`, nên phải dời cả `opens_at`. Ghi lại giá trị cũ trước:

```bash
docker compose exec postgres psql -U dkhp_app -d dkhp -c \
  "SELECT login_opens_at, opens_at FROM registration_period WHERE term = '2026-1';"
docker compose exec postgres psql -U dkhp_app -d dkhp -c \
  "UPDATE registration_period SET login_opens_at = now() + interval '1 day', opens_at = now() + interval '1 day 30 minutes' WHERE term = '2026-1';"
```

Khôi phục sau khi chạy TC02, thay hai giá trị đã ghi lại:

```bash
docker compose exec postgres psql -U dkhp_app -d dkhp -c \
  "UPDATE registration_period SET login_opens_at = '<login_opens_at cũ>', opens_at = '<opens_at cũ>' WHERE term = '2026-1';"
```

TC03:

```bash
curl -s -X POST "$BASE_URL/auth/login" -H "Content-Type: application/json" \
  -d "{\"code\":\"admin\",\"password\":\"$DEV_PASSWORD\"}" | jq .
```

TC04 (lưu lại `enrollmentId`):

```bash
export ENROLL_ID=$(enroll "$JWT" tc04 '[1]' | sed -n '/^{/p' | jq -r '.items[0].enrollmentId')
```

TC05:

```bash
enroll "$(login SV00002)" tc05-a '[11]'
enroll "$(login SV00003)" tc05-b '[11]'
enroll "$JWT" tc05 '[11]'
```

TC06 đến TC08:

```bash
enroll "$JWT" tc06 '[1]'
enroll "$JWT" tc07 '[2]'
enroll "$JWT" tc08 '[13]'
```

TC09:

```bash
enroll "$(login SV00004)" tc09 '[1,3,5,6,7,9,18]'
```

TC10 và TC11:

```bash
enroll "$JWT" tc10 '[3]'
enroll "$JWT" tc10 '[3]'   # lần hai: xem header X-Idempotent-Replay
enroll "$JWT" tc10 '[5]'   # TC11
```

TC13: reset dữ liệu đăng ký, cho một sinh viên ngoài nhóm SV00001–SV00050 giữ trước 1 chỗ của lớp 11 (sĩ số 2), rồi chạy script. Kịch bản a mong đợi đúng 1 lượt 201 và 49 lượt 409; sau đó chạy bất biến.

```bash
docker compose exec -T postgres psql -U dkhp_app -d dkhp -f - < load/scripts/reset_enrollment.sql
enroll "$(login SV00999)" tc13-pre '[11]'
bash load/scripts/concurrent_test.sh --base-url "$BASE_URL" --student-password "$DEV_PASSWORD"
docker compose exec -T postgres psql -U dkhp_app -d dkhp -f - < docker/verify/invariants.sql
```

TC12 và TC14 (chạy cùng một lệnh hai lần):

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X DELETE "$BASE_URL/enrollments/$ENROLL_ID" -H "Authorization: Bearer $JWT"
```

## Thứ tự

Chạy theo thứ tự TC01, TC03, TC04 đến TC12, TC14, TC02. TC06, TC07, TC08, TC12 cần TC04 chạy trước; TC11 cần TC10; TC14 cần TC12. TC02 thay đổi giờ đăng nhập nên chạy cuối cùng. TC13 chạy riêng, trên dữ liệu vừa reset.

## Kết quả

| Mã | Kết quả (Đạt / Không đạt / Bỏ qua) | Ngày chạy | Ghi chú |
| --- | --- | --- | --- |
| TC01 | Đạt | 08/12/2026 | `tokenType` = `Bearer`, `expiresIn` = 3600 |
| TC02 | Đạt | 08/12/2026 | 403 `LOGIN_NOT_OPEN`; đã khôi phục giờ mở |
| TC03 | Đạt | 08/12/2026 | 403 `ADMIN_LOGIN_LOCKED` |
| TC04 | Đạt | 08/12/2026 | 201, `X-Idempotent-Replay: false` |
| TC05 | Đạt | 08/12/2026 | 409 `SECTION_FULL`, lớp 11 dừng ở 2/2 |
| TC06 | Đạt | 08/12/2026 | 409 `SECTION_ALREADY_ENROLLED` |
| TC07 | Đạt | 08/12/2026 | 409 `COURSE_ALREADY_ENROLLED` |
| TC08 | Đạt | 08/12/2026 | 422 `SESSION_CONFLICT` |
| TC09 | Đạt | 08/12/2026 | 422 `CREDIT_LIMIT_EXCEEDED`, SV00004 không có lượt nào |
| TC10 | Đạt | 08/12/2026 | Body giống lần đầu, `X-Idempotent-Replay: true` |
| TC11 | Đạt | 08/12/2026 | 409 `IDEMPOTENCY_KEY_REUSED` |
| TC12 | Đạt | 08/12/2026 | 204, `enrolled_count` lớp 1 giảm 1 |
| TC13 | Đạt | 08/12/2026 | 4/4 kịch bản; 1 lượt 201, 49 lượt 409; bảy bất biến PASS |
| TC14 | Đạt | 08/12/2026 | 404 `ENROLLMENT_NOT_FOUND`, `enrolled_count` không đổi |

Chạy trên Docker Compose local (commit `11bbb13`), dữ liệu từ `seed_dev.sql` với 1000 sinh viên.
