package vn.edu.vnu.registration;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfSystemProperty;
import org.springframework.core.io.FileSystemResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.jdbc.datasource.init.ResourceDatabasePopulator;
import org.testcontainers.containers.PostgreSQLContainer;
import vn.edu.vnu.registration.data.EnrollmentRepositoryImpl;
import vn.edu.vnu.registration.data.metrics.QueryTimer;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

@EnabledIfSystemProperty(named = "pg16", matches = "true")
class Postgres16Test {
    @Test
    void schemaBatchAndCleanup() throws Exception {
        try (var pg = new PostgreSQLContainer<>("postgres:16")
                .withCommand("postgres", "-c", "shared_preload_libraries=pg_stat_statements")) {
            pg.start();
            var ds = new DriverManagerDataSource(pg.getJdbcUrl(), pg.getUsername(), pg.getPassword());
            new ResourceDatabasePopulator(new FileSystemResource("docker/initdb/v1__initdb.sql")).execute(ds);
            var db = new JdbcTemplate(ds);
            db.execute(Files.readString(Path.of("docker/migrations/V2__expire_completed_requests.sql")));
            db.execute("INSERT INTO account VALUES(1,'SV','name','test','STUDENT')");
            db.execute("INSERT INTO registration_period VALUES('2026-1',now(),now(),now()+interval '1 day','OPEN',20)");
            new ResourceDatabasePopulator(new FileSystemResource("load/scripts/batch_fixture.sql")).execute(ds);
            var repo = new EnrollmentRepositoryImpl(db, new QueryTimer(new SimpleMeterRegistry()));
            var tx = new TransactionTemplate(new DataSourceTransactionManager(ds));
            tx.executeWithoutResult(status -> {
                db.queryForList("SELECT id FROM section ORDER BY id FOR UPDATE");
                assertThat(repo.enrollBatch(1, List.of(10001L, 10002L))).hasSize(2);
            });
            assertThat(repo.enrollmentFacts(1, "2026-1")).hasSize(2);
            db.execute("CREATE EXTENSION pg_stat_statements");
            db.execute("INSERT INTO registration_period VALUES('2025-1',now(),now(),now()+interval '1 day','CLOSED',20)");
            db.execute("""
                    INSERT INTO section(id,course_code,term,lecturer,capacity,session)
                    SELECT 20000+i,'BENCH1',CASE WHEN i%20=0 THEN '2026-1' ELSE '2025-1' END,'T',20,1
                    FROM generate_series(1,50000) i
                    """);
            db.execute("ANALYZE section");
            String plan = """
                    EXPLAIN (ANALYZE, BUFFERS)
                    SELECT id FROM section WHERE term='2026-1' AND enrolled_count<capacity AND id>20000
                    ORDER BY id LIMIT 100
                    """;
            System.out.println("Before: " + db.queryForList(plan, String.class));
            tx.executeWithoutResult(status -> {
                db.execute("CREATE INDEX trial_section_term_id ON section(term,id)");
                System.out.println("After: " + db.queryForList(plan, String.class));
                status.setRollbackOnly();
            });
            assertThat(db.queryForObject("SELECT count(*) FROM pg_stat_statements WHERE query LIKE '%enrolled_count%'", Long.class))
                    .isPositive();
            db.execute("""
                    INSERT INTO idempotency_record(student_id,idempotency_key,request_hash,state,response_status,response_body,expires_at)
                    SELECT 1,i::text,'hash','COMPLETED',201,'{}',now()-interval '1 hour' FROM generate_series(1,1001) i
                    """);
            assertThat(db.queryForObject("SELECT expire_completed_requests()", Long.class)).isEqualTo(1000);
            assertThat(db.queryForObject("SELECT expire_completed_requests()", Long.class)).isOne();
        }
    }
}
