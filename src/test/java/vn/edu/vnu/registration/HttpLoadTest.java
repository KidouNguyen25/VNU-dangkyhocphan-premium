package vn.edu.vnu.registration;

import io.zonky.test.db.postgres.embedded.EmbeddedPostgres;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfSystemProperty;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalManagementPort;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.core.io.FileSystemResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.init.ResourceDatabasePopulator;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.ArrayList;
import java.util.Set;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;

@EnabledIfSystemProperty(named = "k6", matches = "true")
@org.springframework.boot.test.autoconfigure.actuate.observability.AutoConfigureObservability
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "management.server.port=0", "server.address=127.0.0.1", "app.rate-limit.ip=10000000",
        "app.rate-limit.account=1000000", "app.rate-limit.login=10000", "logging.level.root=WARN",
        "logging.level.vn.edu.vnu.registration.api.ApiSecurityFilter=${accessLog:WARN}"})
class HttpLoadTest {
    private static final EmbeddedPostgres PG = BackendIntegrationTest.postgres();
    @LocalServerPort int port;
    @LocalManagementPort int management;

    @DynamicPropertySource
    static void configure(DynamicPropertyRegistry registry) {
        String secret = UUID.randomUUID().toString();
        registry.add("app.jwt.secret", () -> secret);
        registry.add("spring.datasource.url", () -> PG.getJdbcUrl("api_test", "postgres"));
        registry.add("spring.datasource.username", () -> "api_test");
        registry.add("spring.datasource.password", () -> "local-test-only");
    }

    @AfterAll
    static void close() throws Exception { PG.close(); }

    private void preLogin(Path file, int count) throws Exception {
        var mapper = new ObjectMapper();
        var tokens = new ArrayList<String>();
        var uri = URI.create("http://127.0.0.1:" + port + "/api/v1/auth/login");
        try (var client = HttpClient.newHttpClient()) {
            for (int id = 1; id <= count; id++) {
                var payload = mapper.writeValueAsString(java.util.Map.of("code", "SV%05d".formatted(id), "password", "password123"));
                var req = HttpRequest.newBuilder(uri).header("Content-Type", "application/json")
                        .POST(HttpRequest.BodyPublishers.ofString(payload)).build();
                var response = client.send(req, HttpResponse.BodyHandlers.ofString());
                assertThat(response.statusCode()).isEqualTo(200);
                tokens.add(mapper.readTree(response.body()).required("accessToken").asText());
            }
        }
        assertThat(tokens).doesNotHaveDuplicates();
        mapper.writeValue(file.toFile(), tokens);
    }

    @Test
    void runLocalScenarios() throws Exception {
        var db = new JdbcTemplate(PG.getPostgresDatabase());
        int vus = Integer.getInteger("vus", 4);
        assertThat(vus).isBetween(1, 10000);
        db.update("""
                INSERT INTO account(code, full_name, password_hash, role)
                SELECT 'SV'||lpad(i::text,5,'0'),'Student',?,'STUDENT' FROM generate_series(1,?) i
                """, new BCryptPasswordEncoder(10).encode("password123"), Math.max(1000, vus));
        db.execute("INSERT INTO registration_period VALUES('2026-1',now(),now(),now()+interval '1 day','OPEN',20)");
        db.execute("INSERT INTO course SELECT 'C'||i,'Test',1,'' FROM generate_series(1,36) i");
        db.execute("""
                INSERT INTO section(id,course_code,term,lecturer,capacity,session)
                SELECT i,'C'||i,'2026-1','Lecturer',CASE WHEN i=1 THEN 1 ELSE 30 END,1 FROM generate_series(1,36) i
                """);
        new ResourceDatabasePopulator(new FileSystemResource("load/scripts/batch_fixture.sql")).execute(PG.getPostgresDatabase());
        new ResourceDatabasePopulator(new FileSystemResource("load/scripts/phase3_fixture.sql")).execute(PG.getPostgresDatabase());
        var checks = Files.readString(Path.of("docker/verify/invariants.sql")).lines()
                .filter(line -> !line.startsWith("\\") && !line.startsWith("--"))
                .collect(java.util.stream.Collectors.joining("\n")).trim().split(";");
        assertThat(checks).hasSize(7);
        int repeats = Integer.getInteger("repeats", 1);
        var tokenFile = Files.createTempFile(Path.of("target"), "k6-token-", ".json").toAbsolutePath();
        try {
            for (String mode : System.getProperty("modes", "full,login,read,single,hot,distributed,batch,replay").split(",")) {
                boolean prepared = Set.of("preauth", "mixed", "hot-storm", "spread-storm").contains(mode);
                if (prepared && Files.size(tokenFile) == 0) preLogin(tokenFile, vus);
                for (int trial = 1; trial <= repeats; trial++) {
                    String sample = mode + "-" + trial;
                    db.execute("TRUNCATE idempotency_record, enrollment RESTART IDENTITY");
                    db.execute("UPDATE section SET enrolled_count=0");
                    db.update("UPDATE section SET capacity=? WHERE id=1", mode.equals("hot-storm") ? 100 : 1);
                    var process = new ProcessBuilder("k6", "run", "--quiet", "--no-usage-report",
                            "--summary-export=target/k6-" + sample + ".json", "load/k6/full_scenario.js");
                    var env = process.environment();
                    env.put("BASE_URL", "http://127.0.0.1:" + port + "/api/v1");
                    env.put("VUS", System.getProperty("vus", "4"));
                    env.put("MODE", mode);
                    env.put("BATCH_SIZE", System.getProperty("batchSize", "5"));
                    env.put("RAMP", System.getProperty("ramp", "1s"));
                    env.put("HOLD", System.getProperty("hold", "2s"));
                    env.put("STUDENT_PASSWORD", "password123");
                    env.remove("TOKENS");
                    if (prepared) env.put("TOKENS", tokenFile.toString());
                    env.put("WAVE", System.getProperty("wave", "5s"));
                    env.put("WIDTH", System.getProperty("width", "5"));
                    env.put("SKEW", System.getProperty("skew", "0"));
                    var child = process.redirectErrorStream(true)
                            .redirectOutput(Path.of("target", "k6-" + sample + ".log").toFile()).start();
                    try {
                        assertThat(child.waitFor(mode.equals("login-wave") ? 1080 : 180, TimeUnit.SECONDS)).isTrue();
                        if (Boolean.getBoolean("measureOverload")) assertThat(child.exitValue()).isIn(0, 99);
                        else assertThat(child.exitValue()).as(mode).isZero();
                    } finally {
                        child.destroyForcibly();
                    }
                    if (mode.equals("hot-storm")) {
                        assertThat(db.queryForObject("SELECT enrolled_count FROM section WHERE id=1", Integer.class))
                                .isEqualTo(Math.min(vus,100));
                    }
                    for (var check : checks) assertThat(db.queryForList(check)).as(mode).isEmpty();
                }
            }
        } finally {
            Files.deleteIfExists(tokenFile);
        }
        try (var client = HttpClient.newHttpClient()) {
            var uri = URI.create("http://127.0.0.1:" + management + "/actuator/prometheus");
            var response = client.send(HttpRequest.newBuilder(uri).build(), HttpResponse.BodyHandlers.ofString());
            assertThat(response.statusCode()).isEqualTo(200);
            var publicUri = URI.create("http://127.0.0.1:" + port + "/actuator/prometheus");
            assertThat(client.send(HttpRequest.newBuilder(publicUri).build(), HttpResponse.BodyHandlers.discarding())
                    .statusCode()).isNotEqualTo(200);
            assertThat(response.body()).contains("hikaricp_connections");
        }
    }
}
