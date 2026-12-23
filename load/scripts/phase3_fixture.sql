INSERT INTO course(code,name,credits)
SELECT 'P3C'||i,'Stress '||i,1 FROM generate_series(1,5) i;
INSERT INTO section(id,course_code,term,lecturer,capacity,session)
SELECT 20001+i,'P3C'||(1+i%5),'2026-1','Test',100,1 << (i%5) FROM generate_series(0,499) i;
