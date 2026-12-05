package vn.edu.vnu.registration.api;

import io.swagger.v3.oas.annotations.Hidden;
import jakarta.annotation.PreDestroy;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.edu.vnu.registration.domain.Outcome;
import vn.edu.vnu.registration.domain.RegistrationService;
import vn.edu.vnu.registration.domain.auth.model.Identity;
import vn.edu.vnu.registration.domain.exception.BusinessException;

import java.net.URI;
import java.time.Duration;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.*;

import static vn.edu.vnu.registration.domain.exception.BusinessException.error;

@RestController
@Hidden
@ConditionalOnProperty(name = "app.experimental.queue", havingValue = "true")
@RequestMapping("/api/v1/enrollments/queue")
public class EnrollmentQueueController {
    private static final int SHARDS = 4;
    private static final long RETENTION_NANOS = Duration.ofMinutes(2).toNanos();

    private final RegistrationService service;
    private final Semaphore slots = new Semaphore(16_000);
    private final ConcurrentMap<UUID, Ticket> tickets = new ConcurrentHashMap<>();
    private final ThreadPoolExecutor[] workers = new ThreadPoolExecutor[SHARDS];
    private final ScheduledExecutorService cleanup = Executors.newSingleThreadScheduledExecutor();

    public EnrollmentQueueController(RegistrationService service) {
        this.service = service;
        for (int i = 0; i < SHARDS; i++) {
            workers[i] = new ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS, new ArrayBlockingQueue<>(64));
        }
        cleanup.scheduleWithFixedDelay(this::removeExpired, 30, 30, TimeUnit.SECONDS);
    }

    public record SingleSection(@Positive long sectionId) {}

    @PostMapping
    public ResponseEntity<?> submit(@AuthenticationPrincipal Identity student,
                                    @RequestHeader("Idempotency-Key") @Size(min = 1, max = 128) String key,
                                    @Valid @RequestBody SingleSection request) {
        if (!slots.tryAcquire()) return busy();
        UUID id = UUID.randomUUID();
        Ticket ticket = new Ticket(student.accountId());
        tickets.put(id, ticket);
        try {
            int shard = Math.floorMod(Long.hashCode(request.sectionId()), SHARDS);
            workers[shard].execute(() -> complete(ticket, key, request.sectionId()));
        } catch (RejectedExecutionException e) {
            tickets.remove(id);
            slots.release();
            return busy();
        }
        var uri = URI.create("/api/v1/enrollments/queue/" + id);
        return ResponseEntity.accepted().location(uri).body(Map.of("statusUrl", uri.toString()));
    }

    @GetMapping("/{id}")
    public ResponseEntity<?> result(@AuthenticationPrincipal Identity student, @PathVariable UUID id) {
        Ticket ticket = tickets.get(id);
        if (ticket == null || ticket.studentId != student.accountId()) {
            throw error(404, "QUEUE_REQUEST_NOT_FOUND", "Không tìm thấy yêu cầu.");
        }
        Completion completion = ticket.completion;
        if (completion == null) return ResponseEntity.accepted().build();
        Outcome outcome = completion.outcome();
        return ResponseEntity.ok(Map.of("status", outcome.status(), "body", outcome.body(), "replayed", outcome.replayed()));
    }

    private void complete(Ticket ticket, String key, long sectionId) {
        Outcome outcome;
        try {
            outcome = service.enroll(ticket.studentId, key, java.util.List.of(sectionId));
        } catch (BusinessException e) {
            outcome = new Outcome(e.status(), e.body());
        } catch (RuntimeException e) {
            outcome = new Outcome(500, Map.of("code", "INTERNAL_ERROR", "message", "Không xử lý được yêu cầu."));
        }
        ticket.completion = new Completion(outcome, System.nanoTime());
    }

    private ResponseEntity<?> busy() {
        return ResponseEntity.status(429).header("Retry-After", "1")
                .body(Map.of("code", "ENROLLMENT_QUEUE_FULL", "message", "Hàng đợi đăng ký đã đầy."));
    }

    private void removeExpired() {
        long now = System.nanoTime();
        tickets.forEach((id, ticket) -> {
            Completion completion = ticket.completion;
            if (completion != null && now - completion.finishedAt() >= RETENTION_NANOS && tickets.remove(id, ticket)) {
                slots.release();
            }
        });
    }

    @PreDestroy
    void shutdown() {
        cleanup.shutdownNow();
        for (var worker : workers) worker.shutdownNow();
    }

    private static final class Ticket {
        private final long studentId;
        private volatile Completion completion;

        private Ticket(long studentId) {
            this.studentId = studentId;
        }
    }

    private record Completion(Outcome outcome, long finishedAt) {}
}
