package vn.edu.vnu.registration.domain;

import org.junit.jupiter.api.Test;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class TtlCacheTest {
    private final AtomicLong now = new AtomicLong();
    private final AtomicInteger loads = new AtomicInteger();

    private String load() {
        return "v" + loads.incrementAndGet();
    }

    @Test
    void servesCachedValueUntilTtlThenReloads() {
        var cache = new TtlCache<String, String>(1000, 10, now::get);
        assertThat(cache.get("k", this::load)).isEqualTo("v1");
        now.set(999_000_000L);
        assertThat(cache.get("k", this::load)).isEqualTo("v1");
        now.set(1_000_000_000L);
        assertThat(cache.get("k", this::load)).isEqualTo("v2");
        assertThat(loads).hasValue(2);
    }

    @Test
    void keysAreIndependent() {
        var cache = new TtlCache<String, String>(1000, 10, now::get);
        assertThat(cache.get("a", this::load)).isEqualTo("v1");
        assertThat(cache.get("b", this::load)).isEqualTo("v2");
        assertThat(cache.get("a", this::load)).isEqualTo("v1");
    }

    @Test
    void zeroTtlDisablesCaching() {
        var cache = new TtlCache<String, String>(0, 10, now::get);
        assertThat(cache.enabled()).isFalse();
        cache.get("k", this::load);
        cache.get("k", this::load);
        assertThat(loads).hasValue(2);
        assertThat(cache.size()).isZero();
    }

    @Test
    void invalidateAllForcesReload() {
        var cache = new TtlCache<String, String>(1000, 10, now::get);
        cache.get("k", this::load);
        cache.invalidateAll();
        assertThat(cache.get("k", this::load)).isEqualTo("v2");
    }

    @Test
    void loaderFailureIsNotCached() {
        var cache = new TtlCache<String, String>(1000, 10, now::get);
        assertThatThrownBy(() -> cache.get("k", () -> { throw new IllegalStateException("db down"); }))
                .isInstanceOf(IllegalStateException.class);
        assertThat(cache.get("k", this::load)).isEqualTo("v1");
    }

    @Test
    void sizeIsBoundedByMaxEntries() {
        var cache = new TtlCache<Integer, String>(1000, 3, now::get);
        for (int i = 0; i < 10; i++) cache.get(i, this::load);
        assertThat(cache.size()).isLessThanOrEqualTo(3);
    }

    @Test
    void concurrentMissesLoadOnce() throws Exception {
        var cache = new TtlCache<String, String>(1000, 10, now::get);
        var start = new CountDownLatch(1);
        var pool = Executors.newFixedThreadPool(16);
        try {
            var results = new java.util.ArrayList<java.util.concurrent.Future<String>>();
            for (int i = 0; i < 16; i++) {
                results.add(pool.submit(() -> {
                    start.await();
                    return cache.get("k", () -> {
                        sleep(50);
                        return load();
                    });
                }));
            }
            start.countDown();
            for (var r : results) assertThat(r.get(5, TimeUnit.SECONDS)).isEqualTo("v1");
            assertThat(loads).hasValue(1);
        } finally {
            pool.shutdownNow();
        }
    }

    private static void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
