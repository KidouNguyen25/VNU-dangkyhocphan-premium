history = """
INSERT INTO registration_period (term, login_opens_at, opens_at, closes_at, status, credit_limit)
SELECT 'HIST-' || n, now() - interval '3 days', now() - interval '2 days', now() - interval '1 day', 'CLOSED', 30
FROM generate_series(1,8) n ON CONFLICT DO NOTHING;
INSERT INTO section (id, course_code, term, lecturer, capacity, enrolled_count, session)
SELECT 100+n, (SELECT min(code) FROM course), 'HIST-' || n, 'Historical', 1000, 1000, 1
FROM generate_series(1,8) n ON CONFLICT (id) DO UPDATE SET enrolled_count=1000;
INSERT INTO enrollment (student_id, section_id, status)
SELECT id, 100+n, 'ENROLLED' FROM account CROSS JOIN generate_series(1,8) n WHERE role='STUDENT';
INSERT INTO course (code,name,credits,prerequisite)
VALUES ('PERFREF','Existing current enrollment',1,'') ON CONFLICT DO NOTHING;
INSERT INTO section (id,course_code,term,lecturer,capacity,enrolled_count,session)
SELECT 200,'PERFREF',term,'Current',1000,1000,1 << 26
FROM registration_period WHERE status='OPEN' ON CONFLICT (id) DO UPDATE SET enrolled_count=1000;
INSERT INTO enrollment (student_id,section_id,status)
SELECT id,200,'ENROLLED' FROM account WHERE role='STUDENT';
ANALYZE enrollment;
ANALYZE section;
"""

def historical_data(explain=False):
    import shlex
    base_command = "psql -U dkhp_app -d dkhp -v ON_ERROR_STOP=1 -q -c "
    sh(base_command + shlex.quote(history), env=PG_ENV, show=False)
    if not explain:
        return
    fields = {"control": "s.id,s.course_code,s.term,s.lecturer,s.capacity,s.enrolled_count,s.session,c.name,c.credits,c.prerequisite,e.id,e.created_at",
              "candidate": "s.id,s.course_code,s.session,c.credits"}
    query = f"""EXPLAIN (ANALYZE, BUFFERS)
        SELECT {fields[VARIANT]} FROM enrollment e JOIN section s ON s.id=e.section_id
        JOIN course c ON c.code=s.course_code
        WHERE e.student_id=(SELECT id FROM account WHERE code='SV00001')
        AND e.status='ENROLLED' AND s.term=(SELECT term FROM registration_period WHERE status='OPEN')"""
    if VARIANT == "control":
        query += " ORDER BY s.id"
    result = sh(base_command + shlex.quote(query), env=PG_ENV, show=False)
    (RESULTS / "enrollment-plan.txt").write_text(result.stdout)
