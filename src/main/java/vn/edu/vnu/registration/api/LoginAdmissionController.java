package vn.edu.vnu.registration.api;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import vn.edu.vnu.registration.domain.exception.BusinessException;

import java.util.Map;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

@Component
public final class LoginAdmissionController {
    private final Semaphore permits;
    private final long timeoutMs;
    private final Counter rejected;

    public LoginAdmissionController(@Value("${app.auth.admission.enabled:false}") boolean enabled,
                                    @Value("${app.auth.admission.max-concurrent:3}") int max,
                                    @Value("${app.auth.admission.acquire-timeout-ms:100}") long timeoutMs,
                                    MeterRegistry registry) {
        if (max < 1 || timeoutMs < 0) throw new IllegalArgumentException("Invalid login admission limits");
        this.timeoutMs = timeoutMs;
        this.permits = enabled ? new Semaphore(max, true) : null;
        this.rejected = registry.counter("registration.login.rejected");
        if (enabled) registry.gauge("registration.login.active", permits, s -> max - s.availablePermits());
    }

    public <T> T execute(Supplier<T> login) {
        if (permits == null) return login.get();
        try {
            if (!permits.tryAcquire(timeoutMs, TimeUnit.MILLISECONDS)) throw overloaded();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw overloaded();
        }
        try {
            return login.get();
        } finally {
            permits.release();
        }
    }

    private BusinessException overloaded() {
        rejected.increment();
        return new BusinessException(503, "SERVICE_UNAVAILABLE",
                "Hệ thống đang bận, vui lòng thử lại sau.", Map.of("retryAfter", 2));
    }
}
