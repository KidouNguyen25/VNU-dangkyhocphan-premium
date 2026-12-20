package vn.edu.vnu.registration.api;

import jakarta.annotation.PreDestroy;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;
import redis.clients.jedis.*;
import redis.clients.jedis.exceptions.JedisException;
import vn.edu.vnu.registration.domain.exception.BusinessException;

import java.util.List;
import java.util.Map;

@Component
@ConditionalOnProperty(name = "app.rate-limit.backend", havingValue = "redis")
public final class RedisRateLimiter implements RateLimiter {
    // One atomic operation. Requests denied in this window must not extend the TTL.
    private static final String TAKE = """
            local count = redis.call('INCR', KEYS[1])
            if count == 1 then redis.call('EXPIRE', KEYS[1], 60) end
            if count > tonumber(ARGV[1]) then return math.max(1, redis.call('TTL', KEYS[1])) end
            return 0
            """;
    private final JedisPooled redis;
    private final int ipLimit, accountLimit, loginLimit;

    public RedisRateLimiter(@Value("${app.rate-limit.ip}") int ipLimit,
                            @Value("${app.rate-limit.account}") int accountLimit,
                            @Value("${app.rate-limit.login}") int loginLimit,
                            @Value("${redis.host}") String host,
                            @Value("${redis.password}") String password) {
        if (ipLimit < 1 || accountLimit < 1 || loginLimit < 1 || password.isBlank()) {
            throw new IllegalArgumentException("Invalid shared limiter configuration");
        }
        this.ipLimit = ipLimit;
        this.accountLimit = accountLimit;
        this.loginLimit = loginLimit;
        var client = DefaultJedisClientConfig.builder().password(password).timeoutMillis(500).build();
        redis = new JedisPooled(new HostAndPort(host, 6379), client);
    }

    public void ip(String ip) { take("ip:" + ip, ipLimit); }
    public void account(long id) { take("account:" + id, accountLimit); }
    public void login(String code) { take("login:" + code, loginLimit); }

    private void take(String key, int limit) {
        try {
            long retry = (Long) redis.eval(TAKE, List.of("dkhp:" + key), List.of(Integer.toString(limit)));
            if (retry > 0) {
                throw new BusinessException(429, "RATE_LIMITED", "Vượt giới hạn yêu cầu, vui lòng thử lại sau.",
                        Map.of("retryAfter", retry));
            }
        } catch (JedisException e) {
            throw BusinessException.error(503, "SERVICE_UNAVAILABLE", "Không kiểm tra được giới hạn yêu cầu.");
        }
    }

    @PreDestroy
    public void close() { redis.close(); }
}
