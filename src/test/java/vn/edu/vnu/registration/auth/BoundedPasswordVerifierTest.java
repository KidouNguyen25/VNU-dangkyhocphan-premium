package vn.edu.vnu.registration.auth;

import org.junit.jupiter.api.Test;
import vn.edu.vnu.registration.domain.auth.BoundedPasswordVerifier;
import vn.edu.vnu.registration.domain.exception.BusinessException;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import static org.assertj.core.api.Assertions.*;

class BoundedPasswordVerifierTest {
    @Test
    void boundsRunningAndQueuedWorkThenReusesSlots() throws Exception {
        var entered = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        var calls = new AtomicInteger();
        var waitingThread = new AtomicReference<Thread>();
        var verifier = new BoundedPasswordVerifier((raw, hash) -> {
            calls.incrementAndGet(); entered.countDown();
            try { if (!release.await(10, TimeUnit.SECONDS)) throw new AssertionError("Timed out"); }
            catch (InterruptedException e) { throw new AssertionError(e); }
            return true;
        }, 1, 1, 5000);
        var pool = Executors.newFixedThreadPool(2);
        try {
            var active = pool.submit(() -> verifier.matches("pw", "hash"));
            assertThat(entered.await(5, TimeUnit.SECONDS)).isTrue();
            var queued = pool.submit(() -> {
                waitingThread.set(Thread.currentThread());
                return verifier.matches("pw", "hash");
            });
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(3);
            while ((waitingThread.get() == null || waitingThread.get().getState() != Thread.State.TIMED_WAITING)
                    && System.nanoTime() < deadline) Thread.yield();
            assertThat(waitingThread.get()).isNotNull();
            assertThat(waitingThread.get().getState()).isEqualTo(Thread.State.TIMED_WAITING);
            assertBusy(() -> verifier.matches("pw", "hash"));
            assertThat(calls.get()).isEqualTo(1);
            release.countDown();
            assertThat(active.get(5, TimeUnit.SECONDS)).isTrue();
            assertThat(queued.get(5, TimeUnit.SECONDS)).isTrue();
            assertThat(verifier.matches("pw", "hash")).isTrue();
        } finally { release.countDown(); pool.shutdownNow(); }
    }

    @Test
    void timeoutDoesNotRunBcryptAndReturnsAdmissionSlot() throws Exception {
        var entered = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        var calls = new AtomicInteger();
        var verifier = new BoundedPasswordVerifier((raw, hash) -> {
            calls.incrementAndGet(); entered.countDown();
            try { if (!release.await(5, TimeUnit.SECONDS)) throw new AssertionError("Timed out"); }
            catch (InterruptedException e) { throw new AssertionError(e); }
            return false;
        }, 1, 1, 20);
        var pool = Executors.newSingleThreadExecutor();
        try {
            var active = pool.submit(() -> verifier.matches("pw", "hash"));
            assertThat(entered.await(5, TimeUnit.SECONDS)).isTrue();
            assertBusy(() -> verifier.matches("pw", "hash"));
            assertThat(calls.get()).isEqualTo(1);
            release.countDown();
            assertThat(active.get(5, TimeUnit.SECONDS)).isFalse();
            assertThat(verifier.matches("pw", "hash")).isFalse();
        } finally { release.countDown(); pool.shutdownNow(); }
    }

    @Test
    void failureAndInterruptionDoNotLeakPermits() {
        var calls = new AtomicInteger();
        var verifier = new BoundedPasswordVerifier((raw, hash) -> {
            if (calls.getAndIncrement() == 0) throw new IllegalStateException("Failure");
            return true;
        }, 1, 0, 100);
        assertThatThrownBy(() -> verifier.matches("pw", "hash")).isInstanceOf(IllegalStateException.class);
        Thread.currentThread().interrupt();
        try {
            assertBusy(() -> verifier.matches("pw", "hash"));
            assertThat(Thread.currentThread().isInterrupted()).isTrue();
        } finally { Thread.interrupted(); }
        assertThat(verifier.matches("pw", "hash")).isTrue();
    }

    @Test
    void rejectsInvalidLimits() {
        assertThatThrownBy(() -> new BoundedPasswordVerifier((r,h) -> true, 0, 0, 0)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new BoundedPasswordVerifier((r,h) -> true, 1, -1, 0)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new BoundedPasswordVerifier((r,h) -> true, 1, 0, -1)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new BoundedPasswordVerifier((r,h) -> true, Integer.MAX_VALUE, 1, 0)).isInstanceOf(IllegalArgumentException.class);
    }

    private static void assertBusy(Runnable action) {
        assertThatThrownBy(action::run).isInstanceOfSatisfying(BusinessException.class, e -> {
            assertThat(e.status()).isEqualTo(503);
            assertThat(e.body().code()).isEqualTo("BCRYPT_BUSY");
        });
    }
}
