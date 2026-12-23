-- Run only on the disposable seed_dev.sql fixture. Ten different courses, sessions and 10 total credits.
INSERT INTO course(code,name,credits)
SELECT 'BENCH' || i, 'Batch ' || i, 1 FROM generate_series(1,10) i
ON CONFLICT (code) DO NOTHING;
INSERT INTO section(id,course_code,term,lecturer,capacity,session)
SELECT 10000+i, 'BENCH' || i, '2026-1','Benchmark', 10000, 1 << (i-1)
FROM generate_series(1,10) i ON CONFLICT (id) DO NOTHING;
