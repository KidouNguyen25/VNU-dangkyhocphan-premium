-- psql against a disposable schema as the owner. All generated data and indexes roll back.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '2s';
INSERT INTO account(code,full_name,password_hash,role)
SELECT 'H'||i,'History','unused','STUDENT' FROM generate_series(1,1000) i;
INSERT INTO course(code,name,credits)
SELECT 'H'||i,'History',1 FROM generate_series(1,7) i;
INSERT INTO registration_period(term,login_opens_at,opens_at,closes_at,status,credit_limit)
SELECT 'H'||i,now()-interval '2 days',now()-interval '1 day',now(),'CLOSED',20
FROM generate_series(0,8) i;
INSERT INTO section(id,course_code,term,lecturer,capacity,enrolled_count,session)
SELECT 40000+t*10+c,'H'||c,'H'||t,'History',1000,0,1 << (c-1)
FROM generate_series(0,8) t CROSS JOIN generate_series(1,7) c;
CREATE TEMP TABLE profiles (student bigint, current_count int, past int);
INSERT INTO profiles
SELECT id,(ARRAY[0,3,5,7])[1+id%4],(ARRAY[0,2,4,8])[1+id%4]
FROM account WHERE code ~ '^H[0-9]+$';
INSERT INTO enrollment(student_id,section_id,status)
SELECT student,s.id,'ENROLLED' FROM profiles CROSS JOIN section s
WHERE s.id BETWEEN 40001 AND 40087
AND ((s.term='H0' AND s.id%10<=current_count)
  OR (s.term<>'H0' AND (s.id-40000)/10<=past));
UPDATE section s SET enrolled_count=(SELECT count(*) FROM enrollment e WHERE e.section_id=s.id)
WHERE id BETWEEN 40001 AND 40087;
ANALYZE enrollment;
ANALYZE section;
CREATE FUNCTION pg_temp.measure(q text, who bigint) RETURNS float LANGUAGE plpgsql AS $$
DECLARE start_at timestamptz; i int;
BEGIN
  EXECUTE q USING who;
  start_at := clock_timestamp();
  FOR i IN 1..100 LOOP EXECUTE q USING who; END LOOP;
  RETURN extract(epoch FROM clock_timestamp()-start_at)*10000;
END $$;
CREATE TEMP VIEW timing AS
WITH queries(kind,projection) AS (VALUES
('full','s.*,c.name,c.prerequisite,c.credits,e.id,e.created_at'),
('facts','s.id,s.course_code,s.session,c.credits'),
('aggregate','array_agg(s.id),array_agg(s.course_code),bit_or(s.session),sum(c.credits)'))
SELECT current_count,past,kind,pg_temp.measure('SELECT '||projection||
' FROM enrollment e JOIN section s ON s.id=e.section_id JOIN course c ON c.code=s.course_code
 WHERE e.student_id=$1 AND e.status=''ENROLLED'' AND s.term=''H0'''||
CASE WHEN kind='full' THEN ' ORDER BY s.id' ELSE '' END,student) AS mean_us
FROM (SELECT current_count,past,min(student) student FROM profiles GROUP BY 1,2) p CROSS JOIN queries;
SELECT 'original' AS plan,* FROM timing;
CREATE INDEX trial_active ON enrollment(student_id,section_id) WHERE status='ENROLLED';
SELECT 'partial' AS plan,* FROM timing;
CREATE INDEX trial_cursor ON section(term,id);
EXPLAIN (ANALYZE,BUFFERS) SELECT id FROM section WHERE term='H0' AND id>0 ORDER BY id LIMIT 100;
ROLLBACK;
