package vn.edu.vnu.registration.domain.auth;

import org.junit.jupiter.api.Test;
import vn.edu.vnu.registration.domain.port.PasswordVerifier;

import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;

class CachingPasswordVerifierTest {
    private final AtomicLong now = new AtomicLong();
    private final AtomicInteger calls = new AtomicInteger();
    private final PasswordVerifier counting = (raw, hash) -> { calls.incrementAndGet(); return ("h:" + raw).equals(hash); };

    @Test
    void zeroTtlMeansNoCache() {
        assertThat(CachingPasswordVerifier.wrap(counting, 0, 10)).isSameAs(counting);
    }

    @Test
    void remembersCorrectPasswordUntilTtl() {
        var v = CachingPasswordVerifier.wrap(counting, 1000, 10, now::get);
        assertThat(v.matches("pw", "h:pw")).isTrue();
        now.set(999_000_000L);
        assertThat(v.matches("pw", "h:pw")).isTrue();
        assertThat(calls).hasValue(1);
        now.set(1_000_000_000L);
        assertThat(v.matches("pw", "h:pw")).isTrue();
        assertThat(calls).hasValue(2);
    }

    @Test
    void wrongPasswordAlwaysReachesDelegate() {
        var v = CachingPasswordVerifier.wrap(counting, 1000, 10, now::get);
        assertThat(v.matches("pw", "h:pw")).isTrue();
        assertThat(v.matches("bad", "h:pw")).isFalse();
        assertThat(v.matches("bad", "h:pw")).isFalse();
        assertThat(calls).hasValue(3);
    }

    @Test
    void newHashDoesNotReuseOldEntry() {
        var v = CachingPasswordVerifier.wrap(counting, 1000, 10, now::get);
        assertThat(v.matches("pw", "h:pw")).isTrue();
        // Đổi mật khẩu: hash mới, mật khẩu cũ không còn đúng
        assertThat(v.matches("pw", "h:new")).isFalse();
        assertThat(calls).hasValue(2);
    }

    @Test
    void clearsWhenFull() {
        var v = CachingPasswordVerifier.wrap(counting, 1000, 2, now::get);
        v.matches("a", "h:a"); v.matches("b", "h:b"); v.matches("c", "h:c");
        assertThat(calls).hasValue(3);
        v.matches("c", "h:c");
        assertThat(calls).hasValue(3);
        v.matches("a", "h:a");
        assertThat(calls).hasValue(4);
    }
}
