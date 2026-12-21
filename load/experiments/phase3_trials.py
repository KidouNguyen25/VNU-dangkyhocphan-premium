# Executed in the isolated CPU notebook assembled by phase3.py.
import concurrent.futures
import re
import statistics
import psutil

assert BASE_URL == 'http://127.0.0.1:8080/api/v1'
records = []
db_cmd = ['psql','-U','dkhp_app','-d','dkhp','-v','ON_ERROR_STOP=1','-q']
def db_call(*args):
    return subprocess.check_output(db_cmd + list(args), env=PG_ENV, cwd=SRC, text=True)

def sql(cmd):
    return db_call('-Atc',cmd).strip()

def issue(i):
    status, response = api('POST', '/auth/login', {'code': f'SV{i:05}', 'password': STUDENT_PASSWORD})
    if status != 200:
        raise RuntimeError(f'Pre-login HTTP {status}')
    return json.loads(response)['accessToken']

def run_case(mode, count, trial, **opts):
    sql('TRUNCATE enrollment,idempotency_record RESTART IDENTITY; UPDATE section SET enrolled_count=0')
    if mode == 'hot-storm':
        sql('UPDATE section SET capacity=100 WHERE id=1')
    path = RESULTS / f'{mode}-{count}-{trial}.json'
    env = dict(BASE_URL=BASE_URL, STUDENT_PASSWORD=STUDENT_PASSWORD, VUS=str(count), MODE=mode, **opts)
    if SMOKE:
        env.update(RAMP='1s',HOLD='2s')
    cmd = ['k6','run','--quiet','--no-usage-report','--summary-export',str(path)]
    for key,value in env.items():
        cmd.extend(['-e',key+'='+value])
    proc = subprocess.Popen(cmd+['load/k6/full_scenario.js'], cwd=SRC, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    java, client = psutil.Process(app.pid), psutil.Process(proc.pid)
    cpu, rss, gen = [], [], []
    java.cpu_percent()
    client.cpu_percent()
    while proc.poll() is None:
        time.sleep(1)
        cpu.append(java.cpu_percent())
        rss.append(java.memory_info().rss / 2**20)
        try:
            gen.append(client.cpu_percent())
        except psutil.NoSuchProcess:
            pass
    assert proc.returncode in (0,99), (mode,proc.returncode)
    m = json.loads(path.read_text())['metrics']
    checks = db_call('-f','docker/verify/invariants.sql')
    assert re.findall(r'\((\d+) rows?\)',checks) == ['0'] * 7
    def metric(key,stat='count',default=0):
        return m.get(key,{}).get(stat,default)
    success = metric('registrations_completed')
    attempts = metric('registration_attempts')
    if mode == 'hot-storm':
        assert success <= 100 and int(sql('SELECT enrolled_count FROM section WHERE id=1')) == success
    row = dict(build=label,mode=mode,vus=count,trial=trial,requests=metric('http_reqs'),
               rps=metric('http_reqs','rate'),p95=metric('http_req_duration','p(95)'),
               p99=metric('http_req_duration','p(99)'),login95=metric('login_duration_ms','p(95)',None),
               enroll95=metric('enroll_duration_ms','p(95)',None),attempts=attempts,success=success,
               logins=metric('login_success'),overload=metric('login_overload'),errors=metric('error_rate','value'),
               errors_count=metric('error_rate','passes'),cpu=statistics.mean(cpu),mb=max(rss),
               k6cpu=statistics.mean(gen) if gen else None,invariants=7,exit=proc.returncode)
    records.append(row)
    (OUT_DIR/'trials.json').write_text(json.dumps(records,indent=2))
    print(label,mode,count,trial,row['requests'],row['errors'],flush=True)


def restart():
    global app, app_log
    app.terminate()
    app.wait(timeout=45)
    app_log.close()
    exec(START,globals())

def session(name, version, options, cases):
    global SRC, JAR, RESULTS, VARIANT, label, START
    label = name
    VARIANT = version
    SRC = WORK / version
    JAR = next((SRC/'target').glob('course-registration-*.jar'))
    RESULTS = OUT_DIR / name
    RESULTS.mkdir(exist_ok=True)
    START = launch.replace('app_log = open',f'app_env.update({options!r})\napp_log = open')
    exec(INIT,globals())
    exec(START,globals())
    tokens = SRC/'load/k6/phase3-tokens.json'
    try:
        old_capacity = int(sql('SELECT capacity FROM section WHERE id=1'))
        for mode,count,trial in cases:
            if mode == 'prepare':
                start = time.monotonic()
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    values = list(pool.map(issue, range(1,count+1)))
                tokens.write_text(json.dumps(values))
                tokens.chmod(0o600)
                assert len(set(values)) == count
                print(name,'prelogin',count,time.monotonic()-start,flush=True)
                continue
            if mode == 'restart':
                restart()
                continue
            if mode == 'spread-storm' and trial == 1:
                db_call('-f','load/scripts/phase3_fixture.sql')
            if mode == 'd6' and trial == 1:
                sql(f'TRUNCATE enrollment,idempotency_record; DELETE FROM section WHERE id>=20001; UPDATE section SET enrolled_count=0,capacity={old_capacity} WHERE id=1')
            opts = {}
            if mode in ['mixed','preauth','hot-storm','spread-storm']:
                assert time.monotonic()-start < 3300
                opts['TOKENS']='./phase3-tokens.json'
            if mode == 'spread-storm':
                opts.update(WIDTH='5',SKEW='0')
            run_case(mode,count,trial,**opts)
    finally:
        tokens.unlink(missing_ok=True)
        app.terminate()
        app.wait(timeout=45)
        app_log.close()
        exec(CLEAN,globals())

launch = START
variants = [('B0','control',{}),('B1','phase1',{}),('B2','candidate',{'OBSERVABILITY_MODE':'minimal'})]
for round_id in range(1,2 if SMOKE else 4):
    for name,version,opts in variants:
        cases = [('full',level,round_id) for level in ([5] if SMOKE else [500,1000])]
        session(name+'-'+str(round_id),version,opts,cases)
    variants = variants[1:] + variants[:1]
n = 5 if SMOKE else 10000
for name,version,opts in [('B0','control',{}),('B2','candidate',{'OBSERVABILITY_MODE':'minimal'})]:
    cases = [('prepare',n,0)]
    for mode in ['preauth','mixed','hot-storm','spread-storm'] + ([] if SMOKE else ['d6']):
        for trial in range(1,2 if SMOKE else 4):
            cases.extend([('restart',0,0),(mode,n,trial)])
    session(name+'-stress',version,opts,cases)
