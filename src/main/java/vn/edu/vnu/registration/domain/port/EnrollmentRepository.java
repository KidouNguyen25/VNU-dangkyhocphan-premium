package vn.edu.vnu.registration.domain.port;

import vn.edu.vnu.registration.domain.enrollment.model.Cancellation;
import vn.edu.vnu.registration.domain.enrollment.model.Enrollment;
import vn.edu.vnu.registration.domain.enrollment.model.EnrollmentFacts;
import vn.edu.vnu.registration.domain.enrollment.model.Registered;

import java.util.List;
import java.util.Optional;

public interface EnrollmentRepository {
    List<Registered> registered(long studentId, String term);
    List<EnrollmentFacts> enrollmentFacts(long studentId, String term);
    List<Enrollment> enrollBatch(long studentId, List<Long> sortedIds);
    Enrollment insertReserved(long studentId, long sectionId);
    Enrollment enroll(long studentId, long sectionId);
    Optional<Cancellation> enrollment(long studentId, long enrollmentId);
    void cancel(long studentId, long enrollmentId, long sectionId);
}
