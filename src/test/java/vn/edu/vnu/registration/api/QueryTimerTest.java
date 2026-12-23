package vn.edu.vnu.registration.api;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import vn.edu.vnu.registration.data.metrics.QueryTimer;

import static org.assertj.core.api.Assertions.*;

class QueryTimerTest {
    @Test void detailedModeResetsCountsAfterFailedRequests() {
        var metrics = new SimpleMeterRegistry();
        var timer = new QueryTimer(metrics, QueryTimer.Mode.DETAILED);
        assertThatThrownBy(() -> timer.measured("SELECT id FROM section FOR UPDATE",
                () -> { throw new IllegalStateException(); })).isInstanceOf(IllegalStateException.class);
        timer.finishRequest();
        timer.finishRequest();
        var counts = metrics.get("registration.sql.per.request").summary();
        assertThat(counts.count()).isEqualTo(2);
        assertThat(counts.totalAmount()).isEqualTo(1);
        assertThat(metrics.get("registration.operation").tag("operation", "section.lock").timer().count()).isOne();
    }

    @Test void lightModesDoNotRecordSql() {
        for (var mode : new QueryTimer.Mode[]{QueryTimer.Mode.MINIMAL, QueryTimer.Mode.STANDARD}) {
            var metrics = new SimpleMeterRegistry();
            var timer = new QueryTimer(metrics, mode);
            int result = timer.measured("SELECT 42", () -> 42);
            assertThat(result).isEqualTo(42);
            timer.finishRequest();
            assertThat(timer.queryMillis()).isEqualTo(-1);
            assertThat(metrics.get("registration.sql").timer().count()).isZero();
            assertThat(metrics.get("registration.sql.per.request").summary().count()).isZero();
        }
    }
}
