package vn.edu.vnu.registration.domain.auth;

import vn.edu.vnu.registration.domain.port.PasswordVerifier;

import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

import static vn.edu.vnu.registration.domain.exception.BusinessException.error;

/**
 * Giới hạn số lượt kiểm tra mật khẩu (BCrypt) chạy cùng lúc.
 *
 * <p>Mỗi lượt BCrypt tốn nhiều CPU. Khi hàng trăm lượt đăng nhập chạy song song, chúng chiếm hết CPU,
 * làm mọi request khác (xem lớp, đăng ký, hủy) chậm theo. Lớp này chỉ cho {@code maxConcurrent} lượt chạy
 * cùng lúc. Lượt nào chờ quá {@code waitMillis} thì nhận 503 + {@code Retry-After} để client gửi lại sau,
 * thay vì xếp hàng hàng chục giây.
 */
public final class LimitedPasswordVerifier implements PasswordVerifier {
    private final PasswordVerifier delegate;
    private final Semaphore permits;
    private final long waitMillis;

    private LimitedPasswordVerifier(PasswordVerifier delegate, int maxConcurrent, long waitMillis) {
        this.delegate = delegate;
        this.permits = new Semaphore(maxConcurrent, true);
        this.waitMillis = Math.max(0, waitMillis);
    }

    /** {@code maxConcurrent <= 0} là không giới hạn: trả lại nguyên {@code delegate}. */
    public static PasswordVerifier wrap(PasswordVerifier delegate, int maxConcurrent, long waitMillis) {
        return maxConcurrent <= 0 ? delegate : new LimitedPasswordVerifier(delegate, maxConcurrent, waitMillis);
    }

    @Override
    public boolean matches(String raw, String hash) {
        boolean acquired;
        try {
            acquired = permits.tryAcquire(waitMillis, TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw busy();
        }
        if (!acquired) throw busy();
        try {
            return delegate.matches(raw, hash);
        } finally {
            permits.release();
        }
    }

    private static RuntimeException busy() {
        return error(503, "LOGIN_BUSY", "Đang có nhiều lượt đăng nhập, vui lòng thử lại sau giây lát.");
    }
}
