package vn.edu.vnu.registration.domain.enrollment.model;

import java.time.Instant;

public record Registered(
        Section section,
        long enrollmentId,
        Instant createdAt
) implements EnrollmentView {
    public long sectionId() { return section.id(); }
    public String courseCode() { return section.courseCode(); }
    public int session() { return section.session(); }
    public int credits() { return section.credits(); }
}
