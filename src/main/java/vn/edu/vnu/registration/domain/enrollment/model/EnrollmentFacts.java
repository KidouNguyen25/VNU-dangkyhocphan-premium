package vn.edu.vnu.registration.domain.enrollment.model;

public record EnrollmentFacts(long sectionId, String courseCode, int session, int credits) implements EnrollmentView {}
