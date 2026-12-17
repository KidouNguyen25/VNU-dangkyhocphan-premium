package vn.edu.vnu.registration.api;

import org.junit.jupiter.api.Test;
import org.springframework.jdbc.CannotGetJdbcConnectionException;
import org.springframework.transaction.CannotCreateTransactionException;

import static org.assertj.core.api.Assertions.assertThat;
import static vn.edu.vnu.registration.domain.exception.BusinessException.error;

class ApiExceptionHandlerTest {
    private final ApiExceptionHandler handler = new ApiExceptionHandler();

    @Test
    void poolExhaustedWhenOpeningTransactionIs503WithRetryAfter() {
        // Lỗi này xảy ra ở POST/DELETE /enrollments khi pool hết kết nối; trước đây thành 500.
        var response = handler.database(new CannotCreateTransactionException("Could not open JDBC Connection for transaction"));
        assertThat(response.getStatusCode().value()).isEqualTo(503);
        assertThat(response.getHeaders().getFirst("Retry-After")).isEqualTo(ApiExceptionHandler.RETRY_AFTER_SECONDS);
        assertThat(response.getBody().code()).isEqualTo("SERVICE_UNAVAILABLE");
    }

    @Test
    void poolExhaustedOnPlainQueryIs503WithRetryAfter() {
        var response = handler.database(new CannotGetJdbcConnectionException("timeout"));
        assertThat(response.getStatusCode().value()).isEqualTo(503);
        assertThat(response.getHeaders().getFirst("Retry-After")).isEqualTo(ApiExceptionHandler.RETRY_AFTER_SECONDS);
    }

    @Test
    void translatedBusyDatabaseErrorHasRetryAfter() {
        var response = handler.business(error(503, "SERVICE_UNAVAILABLE", "Dịch vụ đang bận, vui lòng gửi lại yêu cầu."));
        assertThat(response.getStatusCode().value()).isEqualTo(503);
        assertThat(response.getHeaders().getFirst("Retry-After")).isEqualTo(ApiExceptionHandler.RETRY_AFTER_SECONDS);
    }

    @Test
    void ordinaryBusinessErrorHasNoRetryAfter() {
        var response = handler.business(error(409, "SECTION_FULL", "Lớp học phần đã đầy."));
        assertThat(response.getHeaders().getFirst("Retry-After")).isNull();
    }
}
