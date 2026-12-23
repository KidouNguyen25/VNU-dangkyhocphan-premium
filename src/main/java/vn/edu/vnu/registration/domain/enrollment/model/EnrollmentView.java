package vn.edu.vnu.registration.domain.enrollment.model;

public interface EnrollmentView {
    long sectionId();
    String courseCode();
    int session();
    int credits();
}
