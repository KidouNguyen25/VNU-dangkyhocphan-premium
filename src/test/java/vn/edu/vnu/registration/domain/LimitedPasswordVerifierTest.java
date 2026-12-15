package vn.edu.vnu.registration.domain;

import org.junit.jupiter.api.Test;
import vn.edu.vnu.registration.domain.auth.LimitedPasswordVerifier;
import vn.edu.vnu.registration.domain.exception.BusinessException;
import vn.edu.vnu.registration.domain.port.PasswordVerifier;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class LimitedPasswordVerifierTest {
    private final PasswordVerifier plain = (raw, hash) -> raw.equals(hash);

    @Test
    void zeroMeansNoLimit() {
        assertThat(LimitedPasswordVerifier.wrap(plain, 0, 100)).isSameAs(plain);
    }

    @Test
    void rejectsWith503WhenAllPermitsBusyThenRecovers() throws Exception {
        var started = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        PasswordVerifier slow = (raw, hash) -> {
            started.countDown();
            try { release.await(5, TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            return true;
        };
        var limited = LimitedPasswordVerifier.wrap(slow, 1, 50);
        var pool = Executors.newSingleThreadExecutor();
        try {
            var first = pool.submit(() -> limited.matches("a", "a"));
            assertThat(started.await(5, TimeUnit.SECONDS)).isTrue();

            assertThatThrownBy(() -> limited.matches("b", "b"))
                    .isInstanceOfSatisfying(BusinessException.class, e -> {
                        assertThat(e.status()).isEqualTo(503);
                        assertThat(e.body().code()).isEqualTo("LOGIN_BUSY");
                    });

            release.countDown();
            assertThat(first.get(5, TimeUnit.SECONDS)).isTrue();
            assertThat(limited.matches("c", "c")).isTrue();
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void releasesPermitWhenDelegateThrows() {
        PasswordVerifier failing = (raw, hash) -> { throw new IllegalStateException("boom"); };
        var limited = LimitedPasswordVerifier.wrap(failing, 1, 0);
        assertThatThrownBy(() -> limited.matches("a", "a")).isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> limited.matches("a", "a")).isInstanceOf(IllegalStateException.class);
    }
}
