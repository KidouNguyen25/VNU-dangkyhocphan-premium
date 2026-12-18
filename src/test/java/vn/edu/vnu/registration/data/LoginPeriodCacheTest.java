package vn.edu.vnu.registration.data;

import org.junit.jupiter.api.Test;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import vn.edu.vnu.registration.domain.auth.model.PeriodStatus;
import vn.edu.vnu.registration.domain.auth.model.RegistrationPeriod;

import java.time.Duration;
import java.time.Instant;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicLong;

import static org.junit.jupiter.api.Assertions.*;

class LoginPeriodCacheTest {
    private final AtomicLong nanos = new AtomicLong();
    private final RegistrationPeriod period = new RegistrationPeriod("test", Instant.EPOCH,
            Instant.EPOCH, Instant.EPOCH.plusSeconds(3600), PeriodStatus.OPEN, 20);
    private int reads;

    private RegistrationPeriodRepositoryImpl repo(boolean enabled) {
        return new RegistrationPeriodRepositoryImpl(null, null, enabled, Duration.ofSeconds(1), nanos::get) {
            @Override public Optional<RegistrationPeriod> currentPeriod() {
                reads++;
                return Optional.of(period);
            }

            @Override protected int update(String sql, Object... args) { return 1; }
        };
    }

    @Test void expiresFromWriteAndDirectReadsBypassCache() {
        var repo = repo(true);
        assertEquals(period, repo.loginPeriod().orElseThrow());
        nanos.set(900_000_000);
        repo.loginPeriod();
        assertEquals(1, reads);
        repo.currentPeriod();
        assertEquals(2, reads);
        nanos.set(1_000_000_000);
        repo.loginPeriod();
        assertEquals(3, reads);
    }

    @Test void disabledReadsEveryTime() {
        var repo = repo(false);
        repo.loginPeriod();
        repo.loginPeriod();
        assertEquals(2, reads);
    }

    @Test void autoCommitEvictsImmediately() {
        var repo = repo(true);
        repo.loginPeriod();
        repo.upsertPeriod(period);
        repo.loginPeriod();
        assertEquals(2, reads);
    }

    @Test void evictOnlyAfterCommit() {
        var repo = repo(true);
        repo.loginPeriod();
        TransactionSynchronizationManager.initSynchronization();
        try {
            repo.upsertPeriod(period);
            repo.loginPeriod();
            assertEquals(1, reads);
            TransactionSynchronizationManager.getSynchronizations().get(0).afterCommit();
            repo.loginPeriod();
            assertEquals(2, reads);
        } finally {
            TransactionSynchronizationManager.clearSynchronization();
        }
    }

    @Test void rollbackKeepsCache() {
        var repo = repo(true);
        repo.loginPeriod();
        TransactionSynchronizationManager.initSynchronization();
        try {
            repo.upsertPeriod(period);
            var sync = TransactionSynchronizationManager.getSynchronizations().get(0);
            sync.afterCompletion(org.springframework.transaction.support.TransactionSynchronization.STATUS_ROLLED_BACK);
        } finally {
            TransactionSynchronizationManager.clearSynchronization();
        }
        repo.loginPeriod();
        assertEquals(1, reads);
    }

    @Test void rejectInvalidTtl() {
        assertThrows(IllegalArgumentException.class,
                () -> new RegistrationPeriodRepositoryImpl(null, null, true, Duration.ZERO));
    }
}
