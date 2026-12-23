#!/usr/bin/env bash
# Disposable Colima / Docker Compose test. All ports bind to loopback.
set -euo pipefail
ROOT=$(pwd)
mkdir -p "$ROOT/target"
OUT=$(mktemp -d "$ROOT/target/scale.XXXXXX")
WORK=$(mktemp -d "$HOME/vnu-scale.XXXXXX")
project="vnu-scale-${WORK##*.}"
project=$(printf '%s' "$project" | tr '[:upper:]' '[:lower:]')
stack() { docker compose -p "$project" -f docker-compose.yml -f docker-compose.scale.yml "$@"; }
cp -R docker docker-compose.yml docker-compose.scale.yml Dockerfile pom.xml "$WORK/"
mkdir "$WORK/src"
cp -R src/main src/scale "$WORK/src/"
cd "$WORK"
export POSTGRES_DB=dkhp POSTGRES_USER=owner DB_USER=dkhp_api API_PORT=18339 DB_PORT=15499 DB_BIND_ADDR=127.0.0.1
export POSTGRES_PASSWORD=$(openssl rand -hex 18) DB_PASSWORD=$(openssl rand -hex 18)
export JWT_SECRET=$(openssl rand -hex 32) REDIS_PASSWORD=$(openssl rand -hex 24)
export RATE_LIMIT_IP=1000000 RATE_LIMIT_ACCOUNT=100000 RATE_LIMIT_LOGIN=4
export BASE_URL="http://127.0.0.1:$API_PORT/api/v1"
cleanup() {
    stack logs --tail 40 api gateway > "$OUT/containers.log" 2>&1 || true
    stack down -v --rmi local
    cd "$ROOT"
    if [[ $WORK == "$HOME"/vnu-scale.?????? ]]; then rm -rf -- "$WORK"; fi
}
trap cleanup EXIT
db() { stack exec -T postgres psql -v ON_ERROR_STOP=1 -U owner -d dkhp "$@"; }
echo "Test output: $OUT"
for n in 1 2 3; do
    export DB_POOL_SIZE=$((18/n))
    stack up --build -d --scale "api=$n"
    if [[ $n == 1 ]]; then
        db -v students=120 -v pw=password123 -f - < docker/seed/seed_dev.sql
    fi
    ready=0
    for i in $(seq 1 75); do
        ready=$(stack logs api | grep -c 'Started RegistrationApplication' || true)
        if [[ $ready -ge $n ]] && curl -fsS "$BASE_URL/registration" >/dev/null; then break; fi
        sleep 2
    done
    [[ $ready -ge $n ]]
    sleep 5
    for trial in 1 2 3; do
        db -c 'TRUNCATE enrollment,idempotency_record RESTART IDENTITY; UPDATE section SET enrolled_count=0;'
        k6 run --quiet --no-usage-report -e BASE_URL="$BASE_URL" -e MODE=full -e VUS=30 -e ACCOUNT_OFFSET=$((30*(n-1))) \
            -e STUDENT_PASSWORD=password123 -e RAMP=2s -e HOLD=6s --summary-export="$OUT/$n-$trial.json" \
            "$ROOT/load/k6/full_scenario.js" > "$OUT/$n-$trial.log" 2>&1
        db <docker/verify/invariants.sql > "$OUT/check-$n-$trial.log"
        [[ $(grep -c '(0 rows)' "$OUT/check-$n-$trial.log") == 7 ]]
    done
done
for i in 1 2 3 4 5; do
    code=$(curl -sS -o /dev/null -w '%{http_code}' -H "Content-Type: application/json" -X POST \
        -d '{"code":"SV00120","password":"password123"}' "$BASE_URL/auth/login")
    echo "Login $i: $code"
    if [[ $i == 5 ]]; then [[ $code == 429 ]]; else [[ $code == 200 ]]; fi
done
stack stop redis
[[ $(curl -sS -o /dev/null -w '%{http_code}' "$BASE_URL/registration") == 503 ]]
echo 'Redis failure returned 503'
