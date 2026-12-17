package vn.edu.vnu.registration.domain.auth;

import vn.edu.vnu.registration.domain.TtlCache;
import vn.edu.vnu.registration.domain.auth.model.RegistrationPeriod;
import vn.edu.vnu.registration.domain.port.RegistrationPeriodRepository;
import vn.edu.vnu.registration.domain.port.TransactionRunner;

import java.time.Clock;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;

import static vn.edu.vnu.registration.domain.exception.BusinessException.error;

public class RegistrationPeriodService {
    private final RegistrationPeriodRepository periodRepository;
    private final TransactionRunner transactionRunner;
    private final Clock clock;
    private final TtlCache<String, Optional<RegistrationPeriod>> cache;

    public RegistrationPeriodService(RegistrationPeriodRepository periodRepository, TransactionRunner transactionRunner, Clock clock) {
        this(periodRepository, transactionRunner, clock, TtlCache.disabled());
    }

    public RegistrationPeriodService(RegistrationPeriodRepository periodRepository, TransactionRunner transactionRunner, Clock clock,
                                     TtlCache<String, Optional<RegistrationPeriod>> cache) {
        this.periodRepository = periodRepository;
        this.transactionRunner = transactionRunner;
        this.clock = clock;
        this.cache = cache;
    }

    public void ping() {
        periodRepository.ping();
    }

    public Map<String, Object> registration() {
        Map<String, Object> body = new LinkedHashMap<>();
        // Chỉ cache đợt đăng ký; serverTime luôn lấy mới. Kiểm tra đợt khi đăng ký/hủy vẫn đọc thẳng DB.
        body.put("registration", cache.get("current", periodRepository::currentPeriod).orElse(null));
        body.put("serverTime", clock.instant());
        return body;
    }

    public RegistrationPeriod savePeriod(RegistrationPeriod input) {
        if (input.loginOpensAt().isAfter(input.opensAt()) || !input.opensAt().isBefore(input.closesAt())) {
            throw error(400, "VALIDATION_ERROR", "Cần loginOpensAt ≤ opensAt < closesAt.");
        }
        try {
            transactionRunner.runInTransaction(ctx -> {
                periodRepository.upsertPeriod(input);
                return null;
            });
        } finally {
            cache.invalidateAll();
        }
        return input;
    }
}
