package vn.edu.vnu.registration.domain.enrollment;

import vn.edu.vnu.registration.domain.auth.model.RegistrationPeriod;
import vn.edu.vnu.registration.domain.enrollment.model.EnrollmentView;
import vn.edu.vnu.registration.domain.enrollment.model.Registered;
import vn.edu.vnu.registration.domain.enrollment.model.Section;
import vn.edu.vnu.registration.domain.exception.BusinessException;

import java.util.HashSet;
import java.util.List;
import java.util.Map;

import static vn.edu.vnu.registration.domain.exception.BusinessException.sectionError;

public class EnrollmentUtil {
    private EnrollmentUtil() {}

    public static void checkEnrollment(RegistrationPeriod period, List<Section> targets, List<Registered> existing) {
        checkEnrollmentFacts(period, targets, existing);
    }

    public static void checkEnrollmentFacts(RegistrationPeriod period, List<Section> targets, List<? extends EnrollmentView> existing) {
        var sections = new HashSet<Long>();
        var courses = new HashSet<String>();
        int sessions = 0;
        int credits = 0;
        for (var row : existing) {
            sections.add(row.sectionId());
            courses.add(row.courseCode());
            sessions |= row.session();
            credits += row.credits();
        }
        for (var s : targets) {
            if (!s.term().equals(period.term())) throw sectionError(422, "SECTION_TERM_MISMATCH", "Lớp không thuộc đợt đang mở.", s.id());
            if (sections.contains(s.id())) throw sectionError(409, "SECTION_ALREADY_ENROLLED", "Đã đăng ký lớp học phần này.", s.id());
            if (!courses.add(s.courseCode())) throw sectionError(409, "COURSE_ALREADY_ENROLLED", "Đã chọn một lớp của học phần trong kỳ.", s.id());
            if ((sessions & s.session()) != 0) throw sectionError(422, "SESSION_CONFLICT", "Các lớp bị trùng ca học.", s.id());
            sessions |= s.session(); credits += s.credits();
        }
        if (credits > period.creditLimit()) throw new BusinessException(422, "CREDIT_LIMIT_EXCEEDED", "Vượt giới hạn tín chỉ.", Map.of("totalCredits", credits, "creditLimit", period.creditLimit()));
    }
}
