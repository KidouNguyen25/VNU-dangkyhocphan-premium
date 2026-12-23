package vn.edu.vnu.registration.data;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.TransactionStatus;
import org.springframework.transaction.support.TransactionTemplate;
import vn.edu.vnu.registration.data.metrics.QueryTimer;
import vn.edu.vnu.registration.domain.port.TransactionRunner;

import java.util.function.Function;

public class TransactionRunnerImpl extends GenericRepositoryImpl implements TransactionRunner {

    private final TransactionTemplate transactions;
    private final Timer duration;
    private final SectionCache cache;

    public TransactionRunnerImpl(JdbcTemplate jdbc, QueryTimer timer, TransactionTemplate transactions,
                                 MeterRegistry metrics, SectionCache cache) {
        super(jdbc, timer);
        this.duration = metrics.timer("registration.transaction");
        this.cache = cache;
        this.transactions = transactions;
        this.transactions.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
    }

    @Override
    public <T> T runInTransaction(Function<TransactionContext, T> action) {
        try {
            java.util.function.Supplier<T> operation = () -> transactions.execute(status -> {
                update("SET LOCAL lock_timeout = '10s'");
                return action.apply(new PgTransactionContext(status));
            });
            T result = timer.detailed() ? duration.record(operation) : operation.get();
            cache.invalidate();
            return result;
        } catch (DataAccessException e) {
            throw translate(e);
        }
    }

    private static class PgTransactionContext implements TransactionContext {
        private final TransactionStatus status;

        PgTransactionContext(TransactionStatus status) {
            this.status = status;
        }

        @Override
        public Object createSavepoint() {
            return status.createSavepoint();
        }

        @Override
        public void rollbackToSavepoint(Object savepoint) {
            status.rollbackToSavepoint(savepoint);
        }
    }
}
