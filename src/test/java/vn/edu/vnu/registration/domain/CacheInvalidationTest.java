package vn.edu.vnu.registration.domain;

import org.junit.jupiter.api.Test;
import vn.edu.vnu.registration.domain.auth.RegistrationPeriodService;
import vn.edu.vnu.registration.domain.auth.model.PeriodStatus;
import vn.edu.vnu.registration.domain.auth.model.RegistrationPeriod;
import vn.edu.vnu.registration.domain.enrollment.SectionService;
import vn.edu.vnu.registration.domain.enrollment.model.Section;
import vn.edu.vnu.registration.domain.enrollment.model.SectionInput;
import vn.edu.vnu.registration.domain.enrollment.model.SectionQuery;
import vn.edu.vnu.registration.domain.exception.BusinessException;
import vn.edu.vnu.registration.domain.port.RegistrationPeriodRepository;
import vn.edu.vnu.registration.domain.port.SectionRepository;
import vn.edu.vnu.registration.domain.port.TransactionRunner;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Function;

import static org.assertj.core.api.Assertions.*;

// Admin saves clear the read cache, a failed save keeps it
class CacheInvalidationTest {
    private static final long LONG_TTL_MS = 60_000;
    private static final Instant NOW = Instant.parse("2026-10-25T03:00:00Z");

    // Runs the action at once, no real transaction
    private static final TransactionRunner TX = new TransactionRunner() {
        @Override
        public <T> T runInTransaction(Function<TransactionContext, T> action) {
            return action.apply(null);
        }
    };

    // Counts list reads, every lock returns one section with the given enrolled count
    private static class FakeSections implements SectionRepository {
        final AtomicInteger reads = new AtomicInteger();
        final int enrolled;

        FakeSections(int enrolled) { this.enrolled = enrolled; }

        @Override public List<Section> sections(SectionQuery query) {
            reads.incrementAndGet();
            return List.of();
        }
        @Override public List<Section> lockSections(List<Long> ids) {
            return List.of(new Section(ids.get(0), "INT3001", "2026-1", "GV", 10, enrolled, 1, "A", 3, null));
        }
        @Override public void lockSectionAdmin(long id) {}
        @Override public void upsertSection(long id, SectionInput s) {}
    }

    // Counts reads of the current period
    private static class FakePeriods implements RegistrationPeriodRepository {
        final AtomicInteger reads = new AtomicInteger();

        @Override public Optional<RegistrationPeriod> currentPeriod() {
            reads.incrementAndGet();
            return Optional.empty();
        }
        @Override public void upsertPeriod(RegistrationPeriod p) {}
        @Override public void ping() {}
    }

    private static final SectionQuery QUERY = new SectionQuery(null, null, null, true, null, 20);
    private static final SectionInput INPUT = new SectionInput("INT3001", "2026-1", "GV", 20, 1);

    @Test void saveSectionClearsSectionCache() {
        var repo = new FakeSections(0);
        var service = new SectionService(repo, TX, LONG_TTL_MS);

        service.sections(QUERY);
        service.sections(QUERY);
        assertThat(repo.reads).hasValue(1);

        service.saveSection(1, INPUT);
        service.sections(QUERY);
        assertThat(repo.reads).hasValue(2);
    }

    @Test void failedSaveSectionKeepsSectionCache() {
        // 30 enrolled is above the new capacity 20, so the save fails with 422
        var repo = new FakeSections(30);
        var service = new SectionService(repo, TX, LONG_TTL_MS);

        service.sections(QUERY);
        assertThatThrownBy(() -> service.saveSection(1, INPUT)).isInstanceOf(BusinessException.class);
        service.sections(QUERY);
        assertThat(repo.reads).hasValue(1);
    }

    @Test void savePeriodClearsPeriodCache() {
        var repo = new FakePeriods();
        var service = new RegistrationPeriodService(repo, TX, Clock.fixed(NOW, ZoneOffset.UTC), LONG_TTL_MS);
        var period = new RegistrationPeriod("2026-1", NOW, NOW, NOW.plusSeconds(3600), PeriodStatus.OPEN, 20);

        service.registration();
        service.registration();
        assertThat(repo.reads).hasValue(1);

        service.savePeriod(period);
        service.registration();
        assertThat(repo.reads).hasValue(2);
    }
}
