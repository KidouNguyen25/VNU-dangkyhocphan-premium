-- Owner maintenance task. No additional privileges for the application account.
CREATE FUNCTION expire_completed_requests() RETURNS bigint LANGUAGE sql AS $$
    WITH expired AS (
        SELECT id FROM idempotency_record
        WHERE expires_at <= statement_timestamp() AND state = 'COMPLETED'
        ORDER BY expires_at LIMIT 1000 FOR UPDATE SKIP LOCKED
    ), removed AS (
        DELETE FROM idempotency_record r USING expired WHERE r.id = expired.id RETURNING r.id
    )
    SELECT count(*) FROM removed
$$;
REVOKE ALL ON FUNCTION expire_completed_requests() FROM PUBLIC;
