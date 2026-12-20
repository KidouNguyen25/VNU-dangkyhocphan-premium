package vn.edu.vnu.registration.data;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.binder.cache.CaffeineCacheMetrics;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import vn.edu.vnu.registration.domain.enrollment.model.Section;
import vn.edu.vnu.registration.domain.enrollment.model.SectionQuery;

import java.time.Duration;
import java.util.List;
import java.util.function.Function;

@Component
public final class SectionCache {
    private final Cache<SectionQuery, List<Section>> pages;

    public SectionCache(@Value("${app.cache.sections:false}") boolean enabled, MeterRegistry metrics) {
        pages = enabled ? Caffeine.newBuilder().maximumSize(512).expireAfterWrite(Duration.ofSeconds(1))
                .recordStats().build() : null;
        if (enabled) CaffeineCacheMetrics.monitor(metrics, pages, "sections");
    }

    public List<Section> read(SectionQuery key, Function<SectionQuery, List<Section>> loader) {
        return pages == null ? loader.apply(key) : pages.get(key, q -> List.copyOf(loader.apply(q)));
    }

    public void invalidate() {
        if (pages != null) pages.invalidateAll();
    }
}
