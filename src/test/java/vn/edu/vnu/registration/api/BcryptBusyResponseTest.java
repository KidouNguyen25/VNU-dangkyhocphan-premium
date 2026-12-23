package vn.edu.vnu.registration.api;

import org.junit.jupiter.api.Test;
import vn.edu.vnu.registration.domain.exception.BusinessException;
import java.util.Map;
import static org.assertj.core.api.Assertions.*;

class BcryptBusyResponseTest {
    @Test
    void retryAfterIsReturnedForOverloadOnly() {
        var handler = new ApiExceptionHandler();
        var busy = handler.business(new BusinessException(503, "BCRYPT_BUSY", "Busy", Map.of("retryAfter", 1)));
        assertThat(busy.getStatusCode().value()).isEqualTo(503);
        assertThat(busy.getHeaders().getFirst("Retry-After")).isEqualTo("1");
        assertThat(busy.getHeaders().getCacheControl()).isEqualTo("no-store");
        var other = handler.business(new BusinessException(503, "AUTH_NOT_CONFIGURED", "Missing config"));
        assertThat(other.getHeaders().containsKey("Retry-After")).isFalse();
    }
}
