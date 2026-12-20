package vn.edu.vnu.registration.api;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import vn.edu.vnu.registration.domain.exception.BusinessException;

import java.time.Clock;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.Iterator;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import java.util.Map;

@Component
@EnableScheduling
@ConditionalOnProperty(name="app.rate-limit.backend", havingValue="memory", matchIfMissing=true)
public class MemoryRateLimiter implements RateLimiter {
    private record Window(long expires, int count) {}
    private final Map<String, Window> windows = new ConcurrentHashMap<>();
    private final Clock clock;
    private final int ipLimit, accountLimit, loginLimit;
    private Iterator<Map.Entry<String, Window>> cleanup;
    private final AtomicInteger activeKeys = new AtomicInteger();
    private final int maxKeys;

    public MemoryRateLimiter(Clock clock, int ipLimit, int accountLimit, int loginLimit) {
        this(clock, ipLimit, accountLimit, loginLimit, 50000);
    }

    @org.springframework.beans.factory.annotation.Autowired

    public MemoryRateLimiter(
            Clock clock,
            @Value("${app.rate-limit.ip}") int ipLimit,
            @Value("${app.rate-limit.account}") int accountLimit,
            @Value("${app.rate-limit.login}") int loginLimit,
            @Value("${app.rate-limit.max-keys:50000}") int maxKeys
    ) {
        if (maxKeys < 1) throw new IllegalArgumentException("Invalid key limit");
        this.maxKeys = maxKeys;
        if (ipLimit < 1 || accountLimit < 1 || loginLimit < 1) throw new IllegalArgumentException("Rate limits must be positive");
        this.clock = clock;
        this.ipLimit = ipLimit;
        this.accountLimit = accountLimit;
        this.loginLimit = loginLimit;
    }

    public void ip(String ip) {
        take("ip:" + ip, ipLimit);
    }

    public void account(long id) {
        take("account:" + id, accountLimit);
    }

    public void login(String code) {
        take("login:" + code, loginLimit);
    }


    // Only the scheduler advances this cursor. Conditional removal preserves renewed windows.
    @Scheduled(fixedDelay = 1000)
    synchronized void expireWindows() {
        long now = clock.millis();
        if (cleanup == null || !cleanup.hasNext()) cleanup = windows.entrySet().iterator();
        for (int i = 0; i < 1024 && cleanup.hasNext(); i++) {
            var entry = cleanup.next();
            if (entry.getValue().expires() <= now && windows.remove(entry.getKey(), entry.getValue())) {
                activeKeys.decrementAndGet();
            }
        }
    }

    private void take(String key, int limit) {
        long now = clock.millis();
        windows.compute(key, (k, current) -> {
            if (current == null && activeKeys.incrementAndGet() > maxKeys) {
                activeKeys.decrementAndGet();
                throw limited(60);
            }
            if (current == null || current.expires() <= now) return new Window(now + 60_000, 1);
            if (current.count() >= limit) throw limited((int) Math.max(1, (current.expires() - now + 999) / 1000));
            return new Window(current.expires(), current.count() + 1);
        });
    }

    private BusinessException limited(int seconds) {
        return new BusinessException(429, "RATE_LIMITED", "Vượt giới hạn yêu cầu, vui lòng thử lại sau.", Map.of("retryAfter", seconds));
    }
}
