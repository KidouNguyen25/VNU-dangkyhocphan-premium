package vn.edu.vnu.registration.api;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import vn.edu.vnu.registration.domain.exception.BusinessException;

import java.time.Clock;
import java.util.concurrent.*;
import java.util.stream.IntStream;

import static org.assertj.core.api.Assertions.*;

class AdmissionTest {
    @Test void rejectBeforeDoingWorkAndReleaseOnFailure() {
        var gate = new LoginAdmissionController(true, 1, 0, new SimpleMeterRegistry());
        var failure = catchThrowableOfType(BusinessException.class, () ->
                gate.execute(() -> gate.execute(() -> { throw new AssertionError("should not execute"); })));
        assertThat(failure.status()).isEqualTo(503);
        assertThat(new ApiExceptionHandler().business(failure).getHeaders().getFirst("Retry-After")).isEqualTo("2");
        assertThatThrownBy(() -> gate.execute(() -> { throw new IllegalStateException(); }))
                .isInstanceOf(IllegalStateException.class);
        assertThat(gate.execute(() -> 42)).isEqualTo(42);
    }

    @Test void interruptDoesNotLeakPermit() {
        var gate = new LoginAdmissionController(true, 1, 100, new SimpleMeterRegistry());
        Thread.currentThread().interrupt();
        try {
            assertThatThrownBy(() -> gate.execute(() -> 1)).isInstanceOf(BusinessException.class);
        } finally {
            assertThat(Thread.interrupted()).isTrue();
        }
        assertThat(gate.execute(() -> 2)).isEqualTo(2);
    }

    @Test void expiryReclaimsCapacityWithoutDeletingRenewedKeys() {
        var clock = org.mockito.Mockito.mock(Clock.class);
        org.mockito.Mockito.when(clock.millis()).thenReturn(0L, 0L, 60000L);
        var limiter = new MemoryRateLimiter(clock, 1, 1, 1, 2);
        limiter.account(1);
        limiter.account(2);
        limiter.account(1);
        limiter.expireWindows();
        limiter.account(3);
        var error = catchThrowableOfType(BusinessException.class, () -> limiter.account(1));
        var response = new ApiExceptionHandler().business(error);
        assertThat(response.getStatusCode().value()).isEqualTo(429);
        assertThat(response.getHeaders().getFirst("Retry-After")).isEqualTo("60");
    }

    @Test void enforceQuotaPerKeyUnderContention() throws Exception {
        var limiter = new MemoryRateLimiter(Clock.systemUTC(), 10, 10, 10, 2);
        try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            var results = pool.invokeAll(IntStream.range(0, 200).<Callable<Integer>>mapToObj(i -> () -> {
                try { limiter.account(i % 2); return 1; }
                catch (BusinessException e) { assertThat(e.status()).isEqualTo(429); return 0; }
            }).toList());
            int successes = 0;
            for (var r : results) successes += r.get();
            assertThat(successes).isEqualTo(20);
            assertThatThrownBy(() -> limiter.account(3)).isInstanceOf(BusinessException.class);
        }
    }
}
