package vn.edu.vnu.registration.data;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import com.github.benmanes.caffeine.cache.Ticker;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import java.time.Duration;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import vn.edu.vnu.registration.data.metrics.QueryTimer;
import vn.edu.vnu.registration.domain.auth.model.PeriodStatus;
import vn.edu.vnu.registration.domain.auth.model.RegistrationPeriod;
import vn.edu.vnu.registration.domain.port.RegistrationPeriodRepository;

import java.sql.Timestamp;
import java.util.Optional;

public class RegistrationPeriodRepositoryImpl extends GenericRepositoryImpl implements RegistrationPeriodRepository {
    private static final String PERIOD = "term, login_opens_at, opens_at, closes_at, status, credit_limit";

    private static final String OPEN = "open";
    private final boolean cacheEnabled;
    private final Cache<String, Optional<RegistrationPeriod>> periods;

    public RegistrationPeriodRepositoryImpl(JdbcTemplate jdbc, QueryTimer timer, boolean enabled, Duration ttl) {
        this(jdbc, timer, enabled, ttl, Ticker.systemTicker());
    }

    RegistrationPeriodRepositoryImpl(JdbcTemplate jdbc, QueryTimer timer, boolean enabled, Duration ttl, Ticker ticker) {
        super(jdbc, timer);
        if (ttl.isZero() || ttl.isNegative()) {
            throw new IllegalArgumentException("Login period cache TTL must be positive");
        }
        cacheEnabled = enabled;
        periods = Caffeine.newBuilder().maximumSize(1).ticker(ticker).expireAfterWrite(ttl).recordStats().build();
    }

    @Override
    public Optional<RegistrationPeriod> loginPeriod() {
        return cacheEnabled ? periods.get(OPEN, key -> currentPeriod()) : currentPeriod();
    }

    private void invalidateAfterCommit() {
        if (!cacheEnabled) return;
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            periods.invalidate(OPEN);
            return;
        }
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override
            public void afterCommit() {
                periods.invalidate(OPEN);
            }
        });
    }

    @Override
    public void ping() {
        query("SELECT 1", (rs, row) -> 1);
    }

    @Override
    public Optional<RegistrationPeriod> currentPeriod() {
        return readPeriod(false);
    }

    @Override
    public void upsertPeriod(RegistrationPeriod p) {
        try {
            update("""
                    INSERT INTO registration_period (term, login_opens_at, opens_at, closes_at, status, credit_limit)
                    VALUES (?, ?, ?, ?, ?::registration_status, ?) ON CONFLICT (term) DO UPDATE SET
                      login_opens_at = EXCLUDED.login_opens_at, opens_at = EXCLUDED.opens_at,
                      closes_at = EXCLUDED.closes_at, status = EXCLUDED.status, credit_limit = EXCLUDED.credit_limit
                    """, p.term(), Timestamp.from(p.loginOpensAt()), Timestamp.from(p.opensAt()), Timestamp.from(p.closesAt()), p.status().name(), p.creditLimit());
            invalidateAfterCommit();
        } catch (DataAccessException e) {
            throw translate(e);
        }
    }

    private Optional<RegistrationPeriod> readPeriod(boolean lock) {
        return first(query("SELECT " + PERIOD + " FROM registration_period WHERE status = 'OPEN'" + (lock ? " FOR SHARE" : ""), (rs, row) ->
                new RegistrationPeriod(
                        rs.getString("term"),
                        rs.getTimestamp("login_opens_at").toInstant(),
                        rs.getTimestamp("opens_at").toInstant(),
                        rs.getTimestamp("closes_at").toInstant(),
                        PeriodStatus.valueOf(rs.getString("status")),
                        rs.getInt("credit_limit")
                )
        ));
    }
}
