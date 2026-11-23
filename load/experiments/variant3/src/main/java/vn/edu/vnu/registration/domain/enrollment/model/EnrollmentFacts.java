package vn.edu.vnu.registration.domain.enrollment.model;

public record EnrollmentFacts(long sectionId, String courseCode, int session, int credits) {
    public static EnrollmentFacts from(Section section) {
        return new EnrollmentFacts(section.id(), section.courseCode(), section.session(), section.credits());
    }
}
