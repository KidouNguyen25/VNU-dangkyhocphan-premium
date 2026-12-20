package vn.edu.vnu.registration.domain.port;

import vn.edu.vnu.registration.domain.enrollment.model.Section;
import vn.edu.vnu.registration.domain.enrollment.model.SectionInput;
import vn.edu.vnu.registration.domain.enrollment.model.SectionQuery;

import java.util.List;
import java.util.Optional;

public interface SectionRepository {
    List<Section> sections(SectionQuery query);
    List<Section> lockSections(List<Long> ids);
    Optional<Section> tryReserve(long id);
    void lockSectionAdmin(long id);
    void upsertSection(long id, SectionInput s);
}
