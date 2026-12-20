package vn.edu.vnu.registration.data.metrics;

import io.micrometer.core.instrument.DistributionSummary;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.springframework.stereotype.Component;

import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

@Component
public class QueryTimer {
    private static class Request {
        long nanos;
        int queries;
    }

    private final ThreadLocal<Request> request = ThreadLocal.withInitial(Request::new);
    public enum Mode { MINIMAL, STANDARD, DETAILED }
    private final Mode mode;
    private final MeterRegistry registry;
    private final Timer sql;
    private final DistributionSummary counts;

    public QueryTimer(MeterRegistry metrics) {
        this(metrics, Mode.DETAILED);
    }

    @org.springframework.beans.factory.annotation.Autowired
    public QueryTimer(MeterRegistry metrics,
                      @org.springframework.beans.factory.annotation.Value("${app.observability.mode}") Mode mode) {
        registry = metrics;
        this.mode = mode;
        sql = metrics.timer("registration.sql");
        counts = metrics.summary("registration.sql.per.request");
    }

    public boolean detailed() { return mode == Mode.DETAILED; }

    public <T> T measured(String statement, Supplier<T> action) {
        if (!detailed()) return action.get();
        long start = System.nanoTime();
        try {
            return action.get();
        } finally {
            long elapsed = System.nanoTime() - start;
            Request current = request.get();
            current.nanos += elapsed;
            current.queries++;
            sql.record(elapsed, TimeUnit.NANOSECONDS);
            String operation = null;
            if (statement.contains("idempotency_record")) operation = "idempotency";
            else if (statement.contains("FOR UPDATE")) operation = statement.contains("account") ? "account.lock" : "section.lock";
            else if (statement.contains("INSERT INTO enrollment")) operation = "enrollment.write";
            if (operation != null) registry.timer("registration.operation", "operation", operation)
                    .record(elapsed, TimeUnit.NANOSECONDS);
        }
    }

    public void finishRequest() {
        if (!detailed()) return;
        counts.record(request.get().queries);
        resetTiming();
    }

    public void resetTiming() {
        if (detailed()) request.remove();
    }

    public long queryMillis() {
        return detailed() ? TimeUnit.NANOSECONDS.toMillis(request.get().nanos) : -1;
    }
}
