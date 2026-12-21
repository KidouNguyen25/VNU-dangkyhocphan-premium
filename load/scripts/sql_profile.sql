-- Use psql as owner on an isolated phase-2 database after seed.
\set ON_ERROR_STOP on
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

SELECT queryid, calls, round(mean_exec_time::numeric,3) AS mean_ms,
       round(total_exec_time::numeric,1) AS total_ms, rows, shared_blks_read, shared_blks_hit,
       left(query, 150) AS statement
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
ORDER BY total_exec_time DESC LIMIT 15;

SELECT pid, wait_event, clock_timestamp() - query_start AS wait_upper_bound,
       pg_blocking_pids(pid) AS blockers
FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock';

SELECT deadlocks, xact_commit, xact_rollback FROM pg_stat_database WHERE datname = current_database();

EXPLAIN (ANALYZE, BUFFERS)
SELECT s.id, s.course_code, s.session, c.credits
FROM enrollment e JOIN section s ON s.id=e.section_id JOIN course c ON c.code=s.course_code
WHERE e.student_id=(SELECT id FROM account WHERE code='SV00001')
  AND e.status='ENROLLED' AND s.term='2026-1';

-- Compare cursor scans with and without a candidate index. No permanent DDL.
BEGIN;
SET LOCAL lock_timeout = '1s';
EXPLAIN (ANALYZE, BUFFERS)
SELECT id FROM section WHERE term='2026-1' AND enrolled_count<capacity AND id>10 ORDER BY id LIMIT 100;
CREATE INDEX trial_section_term_id ON section(term,id);
EXPLAIN (ANALYZE, BUFFERS)
SELECT id FROM section WHERE term='2026-1' AND enrolled_count<capacity AND id>10 ORDER BY id LIMIT 100;
ROLLBACK;
