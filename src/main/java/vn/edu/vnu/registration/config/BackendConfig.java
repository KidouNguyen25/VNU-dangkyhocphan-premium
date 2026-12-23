package vn.edu.vnu.registration.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.MeterRegistry;
import io.swagger.v3.oas.models.Components;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.security.SecurityScheme;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.transaction.support.TransactionTemplate;
import vn.edu.vnu.registration.data.*;
import vn.edu.vnu.registration.data.metrics.QueryTimer;
import vn.edu.vnu.registration.domain.RegistrationService;
import vn.edu.vnu.registration.domain.TtlCache;
import vn.edu.vnu.registration.domain.auth.AuthService;
import vn.edu.vnu.registration.domain.auth.BoundedPasswordVerifier;
import vn.edu.vnu.registration.domain.auth.CachingPasswordVerifier;
import vn.edu.vnu.registration.domain.auth.LimitedPasswordVerifier;
import vn.edu.vnu.registration.domain.auth.RegistrationPeriodService;
import vn.edu.vnu.registration.domain.auth.model.Identity;
import vn.edu.vnu.registration.domain.auth.model.Token;
import vn.edu.vnu.registration.domain.enrollment.EnrollmentService;
import vn.edu.vnu.registration.domain.enrollment.SectionService;
import vn.edu.vnu.registration.domain.exception.BusinessException;
import vn.edu.vnu.registration.domain.idempotency.IdempotencyService;
import vn.edu.vnu.registration.domain.port.*;

import javax.sql.DataSource;
import java.time.Clock;
import java.time.Duration;
import java.util.UUID;

import static vn.edu.vnu.registration.domain.exception.BusinessException.error;

@Configuration
public class BackendConfig {
    @Bean
    @ConditionalOnMissingBean
    public Clock clock() { return Clock.systemUTC(); }

    @Bean
    @org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name = "app.observability.mode", havingValue = "minimal")
    io.micrometer.observation.ObservationPredicate disableObservations() {
        return (name, context) -> false;
    }

    @Bean
    public AccountRepository accountRepository(JdbcTemplate jdbc, QueryTimer timer) {
        return new AccountRepositoryImpl(jdbc, timer);
    }

    @Bean
    public RegistrationPeriodRepository registrationPeriodRepository(
            JdbcTemplate jdbc, QueryTimer timer,
            @Value("${app.auth.login-period-cache.enabled:false}") boolean enabled,
            @Value("${app.auth.login-period-cache.ttl:1s}") Duration ttl
    ) {
        return new RegistrationPeriodRepositoryImpl(jdbc, timer, enabled, ttl);
    }

    @Bean
    public SectionRepository sectionRepository(JdbcTemplate jdbc, QueryTimer timer, SectionCache cache) {
        return new SectionRepositoryImpl(jdbc, timer, cache);
    }

    @Bean
    public EnrollmentRepository enrollmentRepository(JdbcTemplate jdbc, QueryTimer timer) {
        return new EnrollmentRepositoryImpl(jdbc, timer);
    }

    @Bean
    public IdempotencyRepository idempotencyRepository(JdbcTemplate jdbc, QueryTimer timer, ObjectMapper json) {
        return new IdempotencyRepositoryImpl(jdbc, timer, json);
    }

    @Bean
    public TransactionRunner transactionRunner(JdbcTemplate jdbc, DataSource ds, QueryTimer timer, MeterRegistry metrics, SectionCache cache) {
        var transactions = new TransactionTemplate(new DataSourceTransactionManager(ds));
        return new TransactionRunnerImpl(jdbc, timer, transactions, metrics, cache);
    }

    @Bean
    public IdempotencyService idempotencyService(IdempotencyRepository repo, TransactionRunner txRunner) {
        return new IdempotencyService(repo, txRunner);
    }

    @Bean
    public AuthService authService(
            AccountRepository aRepo,
            RegistrationPeriodRepository rRepo,
            ObjectProvider<TokenGateway> tokens,
            MeterRegistry metrics, QueryTimer timer,
            Clock clock,
            @Value("${app.auth.bcrypt.enabled:true}") boolean enabled,
            @Value("${app.auth.bcrypt.max-concurrent:8}") int concurrency,
            @Value("${app.auth.bcrypt.queue-capacity:16}") int queueCapacity,
            @Value("${app.auth.bcrypt.max-wait:200ms}") Duration maxWait,
            @Value("${app.login.max-concurrent:0}") int loginMaxConcurrent,
            @Value("${app.login.wait-ms:500}") long loginWaitMs,
            @Value("${app.login.verify-cache-ttl-ms:0}") long verifyCacheTtlMs,
            @Value("${app.security.bcrypt-cost:10}") int bcryptCost
    ) {
        var encoder = new BCryptPasswordEncoder(bcryptCost);
        var bcrypt = metrics.timer("registration.bcrypt");
        PasswordVerifier verifier = (password, hash) -> timer.detailed() ? bcrypt.record(() -> encoder.matches(password, hash)) : encoder.matches(password, hash);
        if (loginMaxConcurrent > 0) {
            verifier = LimitedPasswordVerifier.wrap(verifier, loginMaxConcurrent, loginWaitMs);
        } else if (enabled) {
            verifier = new BoundedPasswordVerifier(verifier, concurrency, queueCapacity, maxWait.toMillis());
        }
        verifier = CachingPasswordVerifier.wrap(verifier, verifyCacheTtlMs, 100_000);
        return new AuthService(aRepo, rRepo, tokens.getIfAvailable(BackendConfig::missingTokenGateway), verifier, encoder.encode(UUID.randomUUID().toString()), clock);
    }

    @Bean
    public EnrollmentService enrollmentService(
            EnrollmentRepository enrollmentRepo,
            SectionRepository sectionRepo,
            RegistrationPeriodRepository periodRepo,
            AccountRepository accountRepo,
            TransactionRunner txRunner,
            IdempotencyService idempotencyService,
            @Value("${app.enrollment.facts:false}") boolean facts,
            @Value("${app.enrollment.batch:true}") boolean batch,
            @Value("${app.enrollment.atomic-single:false}") boolean atomicSingle,
            Clock clock
    ) {
        return new EnrollmentService(enrollmentRepo, sectionRepo, periodRepo, accountRepo, txRunner, idempotencyService, clock,
                new EnrollmentService.Options(facts, batch, atomicSingle));
    }

    @Bean
    public SectionService sectionService(SectionRepository sectionRepo, TransactionRunner txRunner,
                                         @Value("${app.cache.ttl-ms:1000}") long cacheTtlMs) {
        // Giới hạn 10 000 tổ hợp tham số tra cứu khác nhau; vượt thì xóa cả cache.
        return new SectionService(sectionRepo, txRunner, new TtlCache<>(cacheTtlMs, 10_000));
    }

    @Bean
    public RegistrationPeriodService registrationPeriodService(RegistrationPeriodRepository periodRepo, TransactionRunner txRunner, Clock clock,
                                                               @Value("${app.cache.ttl-ms:1000}") long cacheTtlMs) {
        return new RegistrationPeriodService(periodRepo, txRunner, clock, new TtlCache<>(cacheTtlMs, 1));
    }

    @Bean
    public RegistrationService registrationService(
            AuthService authService,
            EnrollmentService enrollmentService,
            SectionService sectionService,
            RegistrationPeriodService periodService,
            Clock clock
    ) {
        return new RegistrationService(authService, enrollmentService, sectionService, periodService, clock);
    }

    public static TokenGateway missingTokenGateway() {
        return new TokenGateway() {
            private BusinessException unavailable() {
                return error(503, "AUTH_NOT_CONFIGURED", "Chưa cấu hình JWT_SECRET.");
            }

            @Override
            public Token issue(Identity identity) { throw unavailable(); }

            @Override
            public Identity verify(String token) { throw unavailable(); }
        };
    }

    @Bean
    public OpenAPI openAPI() {
        return new OpenAPI().info(new Info().title("VNU Đăng ký học phần").version("1.0")
            .description("JSON camelCase; thời gian ISO 8601 UTC. Lỗi có dạng {code, message, details}. Bearer JWT HS256, hết hạn sau 60 phút. Chỗ trống chỉ có giá trị tham khảo."))
            .components(new Components().addSecuritySchemes("bearerAuth", new SecurityScheme()
                .type(SecurityScheme.Type.HTTP).scheme("bearer").bearerFormat("JWT")));
    }
}
