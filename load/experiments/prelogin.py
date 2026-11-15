import concurrent.futures

def prelogin(vus):
    if VARIANT != "candidate":
        return
    accounts = json.loads((SRC / "load/k6/accounts.json").read_text())
    assert len(accounts) >= vus
    db = "psql -U dkhp_app -d dkhp -v ON_ERROR_STOP=1 -Atq"
    old_open = sh(db + " -c \"SELECT opens_at FROM registration_period WHERE status='OPEN'\"", env=PG_ENV, show=False).stdout.strip()
    sh(db + " -c \"UPDATE registration_period SET opens_at=closes_at - interval '1 hour' WHERE status='OPEN'\"", env=PG_ENV, show=False)

    def issue(account):
        start = time.monotonic()
        status, response = api("POST", "/auth/login", {"code": account["code"], "password": STUDENT_PASSWORD})
        if status != 200:
            raise RuntimeError(f"Pre-login returned {status}")
        return json.loads(response)["accessToken"], (time.monotonic() - start) * 1000

    start = time.monotonic()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(vus, 32)) as pool:
            issued = list(pool.map(issue, accounts[:vus]))
    finally:
        import shlex
        sql = "UPDATE registration_period SET opens_at='" + old_open.replace("'", "''") + "' WHERE status='OPEN'"
        sh(db + " -c " + shlex.quote(sql), env=PG_ENV, show=False)
    elapsed = time.monotonic() - start
    (SRC / "load/k6/preissued.json").write_text(json.dumps([token for token, _ in issued]))
    metrics = {"vus": vus, "seconds": elapsed, "p95_ms": float(np.percentile([ms for _, ms in issued], 95))}
    (RESULTS / f"prelogin_{vus}.json").write_text(json.dumps(metrics))
