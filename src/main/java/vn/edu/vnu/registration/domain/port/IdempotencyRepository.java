package vn.edu.vnu.registration.domain.port;

import vn.edu.vnu.registration.domain.Outcome;
import vn.edu.vnu.registration.domain.idempotency.model.SavedResponse;

public interface IdempotencyRepository {
    boolean claimKey(long studentId, String key, String hash);
    SavedResponse lockKey(long studentId, String key);
    // Returns the stored jsonb body, so no second read is needed
    Object completeKey(long studentId, String key, Outcome outcome);
}
