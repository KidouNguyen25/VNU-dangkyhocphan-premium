package vn.edu.vnu.registration.domain.auth;

import vn.edu.vnu.registration.domain.exception.BusinessException;
import vn.edu.vnu.registration.domain.port.PasswordVerifier;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

/** Limits password verification only; DB reads and JWT signing do not hold a slot. */
public final class BoundedPasswordVerifier implements PasswordVerifier {
    private final PasswordVerifier delegate;
    private final Semaphore admitted;
    private final Semaphore running;
    private final long waitMillis;

    public BoundedPasswordVerifier(PasswordVerifier delegate, int concurrency, int queueCapacity, long waitMillis) {
        if (concurrency < 1 || queueCapacity < 0 || waitMillis < 0
                || (long) concurrency + queueCapacity > Integer.MAX_VALUE) {
            throw new IllegalArgumentException("Invalid password verification limits");
        }
        this.delegate = Objects.requireNonNull(delegate);
        this.admitted = new Semaphore(concurrency + queueCapacity);
        this.running = new Semaphore(concurrency, true);
        this.waitMillis = waitMillis;
    }

    @Override
    public boolean matches(String raw, String hash) {
        if (!admitted.tryAcquire()) throw busy();
        boolean acquired = false;
        try {
            acquired = running.tryAcquire(waitMillis, TimeUnit.MILLISECONDS);
            if (!acquired) throw busy();
            return delegate.matches(raw, hash);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw busy();
        } finally {
            if (acquired) running.release();
            admitted.release();
        }
    }

    private BusinessException busy() {
        return new BusinessException(503, "BCRYPT_BUSY", "Xác thực mật khẩu đang quá tải, vui lòng thử lại.",
                Map.of("retryAfter", 1));
    }
}
