package vn.edu.vnu.registration.api;

import org.junit.jupiter.api.Test;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.transaction.CannotCreateTransactionException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class ApiExceptionHandlerTest {
    private final MockMvc mvc = MockMvcBuilders.standaloneSetup(new FailingController())
            .setControllerAdvice(new ApiExceptionHandler())
            .build();

    @Test
    void mapsCannotCreateTransactionExceptionTo503() throws Exception {
        mvc.perform(get("/test/tx-unavailable"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.code").value("SERVICE_UNAVAILABLE"))
                .andExpect(jsonPath("$.message").value("Không thể truy cập cơ sở dữ liệu, vui lòng thử lại."));
    }

    @Test
    void mapsDataAccessExceptionTo503() throws Exception {
        mvc.perform(get("/test/db-unavailable"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.code").value("SERVICE_UNAVAILABLE"))
                .andExpect(jsonPath("$.message").value("Không thể truy cập cơ sở dữ liệu, vui lòng thử lại."));
    }

    @RestController
    static class FailingController {
        @GetMapping("/test/tx-unavailable")
        String txUnavailable() {
            throw new CannotCreateTransactionException("Could not open JDBC Connection for transaction");
        }

        @GetMapping("/test/db-unavailable")
        String dbUnavailable() {
            throw new DataAccessResourceFailureException("Connection pool exhausted");
        }
    }
}
