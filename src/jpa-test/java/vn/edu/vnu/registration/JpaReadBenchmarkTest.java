package vn.edu.vnu.registration;

import jakarta.persistence.EntityManager;
import jakarta.persistence.EntityManagerFactory;
import org.hibernate.SessionFactory;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import vn.edu.vnu.registration.domain.auth.model.Account;
import vn.edu.vnu.registration.domain.auth.model.Role;
import vn.edu.vnu.registration.domain.enrollment.model.Registered;
import vn.edu.vnu.registration.domain.enrollment.model.Section;
import vn.edu.vnu.registration.domain.enrollment.model.SectionQuery;
import vn.edu.vnu.registration.domain.port.*;

import java.time.Instant;
import java.util.*;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;

// Optional projection experiment. No managed entities or Hibernate on the production classpath.
@SpringBootTest(properties = {"spring.jpa.open-in-view=false", "spring.jpa.hibernate.ddl-auto=validate",
        "spring.jpa.properties.hibernate.generate_statistics=true", "logging.level.org.hibernate=WARN",
        "logging.level.root=WARN", "spring.jpa.properties.hibernate.session.events.log=false"})
class JpaReadBenchmarkTest {
    private static final io.zonky.test.db.postgres.embedded.EmbeddedPostgres PG = BackendIntegrationTest.postgres();
    @DynamicPropertySource
    static void configure(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", () -> PG.getJdbcUrl("api_test", "postgres"));
        registry.add("spring.datasource.username", () -> "api_test");
        registry.add("spring.datasource.password", () -> "local-test-only");
    }

    @Autowired EntityManager em;
    @Autowired EntityManagerFactory factory;
    @Autowired AccountRepository accounts;
    @Autowired EnrollmentRepository enrollments;
    @Autowired SectionRepository sections;

    public record Row(Long id, String course, String term, String lecturer, Short capacity, Short count,
                      Integer session, String name, Short credits, String prerequisite, Long enrollmentId, Instant created) {
        Section section() { return new Section(id, course, term, lecturer, capacity, count, session, name, credits, prerequisite); }
        Registered registered() { return new Registered(section(), enrollmentId, created); }
    }
    public record Person(Long id, String code, String name, String hash, String role) {
        Account account() { return new Account(id, code, name, hash, Role.valueOf(role)); }
    }

    private static final String SELECT = """
            SELECT s.id, s.course_code, s.term, s.lecturer, s.capacity, s.enrolled_count, s.session,
                   c.name, c.credits, c.prerequisite,
            """;

    @SuppressWarnings("unchecked")
    private List<Row> rows(boolean history) {
        if (history) {
            return em.createNativeQuery(SELECT + """
                    e.id AS enrollment_id, e.created_at FROM enrollment e JOIN section s ON s.id=e.section_id
                    JOIN course c ON c.code=s.course_code WHERE e.student_id=?1 AND e.status='ENROLLED' ORDER BY s.id
                    """, Row.class).setParameter(1, 1L).getResultList();
        }
        return em.createNativeQuery(SELECT + """
                CAST(NULL AS bigint) AS enrollment_id, CAST(NULL AS timestamptz) AS created_at
                FROM section s JOIN course c ON c.code=s.course_code ORDER BY s.id LIMIT ?1
                """, Row.class).setParameter(1, 100).getResultList();
    }

    @Test
    void compareReadPaths() {
        var db = new JdbcTemplate(PG.getPostgresDatabase());
        db.execute("INSERT INTO account VALUES(1,'SV','name','test','STUDENT')");
        db.execute("INSERT INTO registration_period VALUES('T',now(),now(),now()+interval '1 day','OPEN',20)");
        db.execute("INSERT INTO course SELECT 'C'||i,'Test',1,'' FROM generate_series(1,100) i");
        db.execute("""
                INSERT INTO section(id,course_code,term,lecturer,capacity,session,enrolled_count)
                SELECT i,'C'||i,'T','Lecturer',30,1 << (i%28), (i<=10)::int FROM generate_series(1,100) i
                """);
        db.execute("INSERT INTO enrollment(student_id,section_id,status) SELECT 1,i,'ENROLLED' FROM generate_series(1,10) i");
        compare("sections", () -> sections.sections(new SectionQuery(null,null,null,null,null,100)),
                () -> rows(false).stream().map(Row::section).toList());
        compare("history", () -> enrollments.registered(1, null),
                () -> rows(true).stream().map(Row::registered).toList());
        compare("account", () -> accounts.accountById(1).orElseThrow(),
                () -> ((Person) em.createNativeQuery("SELECT id,code,full_name,password_hash,CAST(role AS text) FROM account WHERE id=?1",
                        Person.class).setParameter(1, 1L).getSingleResult()).account());
    }

    private void compare(String name, Supplier<?> jdbc, Supplier<?> jpa) {
        var stats = factory.unwrap(SessionFactory.class).getStatistics();
        var expected = jdbc.get();
        for (int round = 0; round <= 3; round++) {
            for (var op : round % 2 == 0 ? List.of(jdbc, jpa) : List.of(jpa, jdbc)) {
                stats.clear();
                long[] ns = new long[300];
                for (int i = 0; i < ns.length; i++) {
                    long start = System.nanoTime();
                    Object result = op.get();
                    ns[i] = System.nanoTime() - start;
                    assertThat(result).isEqualTo(expected);
                }
                if (op == jpa) assertThat(stats.getPrepareStatementCount()).isEqualTo(ns.length);
                Arrays.sort(ns);
                System.out.printf(Locale.ROOT,"READ,%s,%s,%d,%.3f,%.3f%n", name, op == jpa ? "jpa" : "jdbc",
                        round, ns[149]/1e6, ns[284]/1e6);
            }
        }
    }
}
