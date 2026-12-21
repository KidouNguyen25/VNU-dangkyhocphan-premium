def launch_api(port, cpuset, pool, heap, name):
    command = ["taskset", "-c", ",".join(map(str, cpuset)), "java", f"-Xmx{heap}",
               f"-XX:ActiveProcessorCount={len(cpuset)}", "-jar", str(JAR)]
    with (RESULTS / f"{name}.log").open("w") as log:
        return subprocess.Popen(command, env={**app_env, "SERVER_PORT": str(port), "METRICS_PORT": str(port + 1000), "DB_POOL_SIZE": str(pool)},
                                stdout=log, stderr=subprocess.STDOUT)

processes = []
if VARIANT == "candidate":
    app = launch_api(8081, cpus[2:], 10, "1g", "registration")
    processes.append(app)
    processes.append(launch_api(8082, cpus[:2], 10, "1g", "login"))
    login_port = 8082
else:
    app = launch_api(8081, cpus, 20, "2g", "combined")
    processes.append(app)
    login_port = 8081
conf = WORK / "nginx.conf"
conf.write_text(f"""
worker_processes 1;
pid {WORK}/nginx.pid;
error_log {RESULTS}/nginx.log;
events {{ worker_connections 8192; }}
http {{
    access_log off;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header Connection "";
    proxy_read_timeout 65s;
    upstream login_api {{ server 127.0.0.1:{login_port}; keepalive 128; }}
    upstream registration_api {{ server 127.0.0.1:8081; keepalive 128; }}
    server {{
        listen 127.0.0.1:8080;
        location = /api/v1/auth/login {{ proxy_pass http://login_api; }}
        location / {{ proxy_pass http://registration_api; }}
    }}
}}
""")
proxy = subprocess.Popen(["nginx", "-c", str(conf), "-g", "daemon off;"])
processes.append(proxy)
login_health = f"http://127.0.0.1:{login_port}/api/v1/health"
for attempt in range(90):
    try:
        with urllib.request.urlopen(login_health, timeout=2) as response:
            if response.status == 200:
                break
    except (OSError, urllib.error.URLError):
        time.sleep(2)
else:
    raise RuntimeError(f"Login API failed to start on port {login_port}")
