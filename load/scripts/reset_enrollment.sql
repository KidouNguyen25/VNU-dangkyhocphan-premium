-- Đưa dữ liệu đăng ký về trạng thái trống trước mỗi lần đo.
-- Chạy bằng tài khoản chủ DB (POSTGRES_USER). Không xóa tài khoản, lớp hay đợt.
BEGIN;
DELETE FROM enrollment;
DELETE FROM idempotency_record;
UPDATE section SET enrolled_count = 0;
COMMIT;
SELECT count(*) AS sections, sum(enrolled_count) AS enrolled FROM section;
