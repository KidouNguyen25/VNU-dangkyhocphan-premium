# Chay toan bo he thong tren may ca nhan va thu luong dang ky hoc phan.
# Cach chay: nhay dup run-local.bat (hoac: powershell -ExecutionPolicy Bypass -File run-local.ps1)
# Ket qua ghi vao run-local.log ben canh file nay.
#
# Tham so (tuy chon):
#   -Vus 100        so VU cho k6
#   -Hold 45s       thoi gian giu tai
#   -SkipBuild      khong build lai image backend
#   -SkipLoad       bo qua buoc k6

param(
    [int]$Vus = 100,
    [string]$Ramp = '15s',
    [string]$Hold = '45s',
    [switch]$SkipBuild,
    [switch]$SkipLoad
)

$ErrorActionPreference = 'Continue'
Set-Location $PSScriptRoot
$Log = Join-Path $PSScriptRoot 'run-local.log'
"" | Out-File -FilePath $Log -Encoding utf8
$Base = $null   # dat trong Main sau khi doc API_PORT tu .env
$Compose = @('compose', '-f', 'docker-compose.yml', '-f', 'docker-compose.local.yml')

function Say([string]$msg, [string]$color = 'White') {
    Write-Host $msg -ForegroundColor $color
    $msg | Out-File -FilePath $Log -Append -Encoding utf8
}

function Step([string]$msg) { Say ""; Say "=== $msg ===" 'Cyan' }

function Run([string[]]$cmdArgs) {
    Say ("> docker " + ($cmdArgs -join ' ')) 'DarkGray'
    $out = & docker @cmdArgs 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
    $out | Out-Host
    $out | Out-File -FilePath $Log -Append -Encoding utf8
    return $code
}

function EnvVal([string]$name, [string]$default) {
    $line = Get-Content .env | Where-Object { $_ -match "^$name=" } | Select-Object -First 1
    if ($line) { return ($line -replace "^$name=", '').Trim() }
    return $default
}

function RandStr([int]$n) {
    -join ((48..57) + (65..90) + (97..122) | Get-Random -Count $n | ForEach-Object { [char]$_ })
}

function Api([string]$method, [string]$path, $body, [hashtable]$headers) {
    if (-not $headers) { $headers = @{} }
    try {
        $p = @{ Uri = "$Base$path"; Method = $method; Headers = $headers; UseBasicParsing = $true; ContentType = 'application/json' }
        if ($body) { $p.Body = $body }
        $r = Invoke-WebRequest @p
        return @{ s = [int]$r.StatusCode; b = [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray()); h = $r.Headers }
    } catch {
        $resp = $_.Exception.Response
        if ($resp) {
            $text = ''
            try { $sr = New-Object IO.StreamReader($resp.GetResponseStream()); $text = $sr.ReadToEnd() } catch {}
            return @{ s = [int]$resp.StatusCode; b = $text; h = $resp.Headers }
        }
        return @{ s = 0; b = $_.Exception.Message; h = @{} }
    }
}

function Expect([string]$name, $res, [int[]]$want) {
    $ok = $want -contains $res.s
    $mark = if ($ok) { 'PASS' } else { 'FAIL' }
    $color = if ($ok) { 'Green' } else { 'Red' }
    $body = "$($res.b)"
    if ($body.Length -gt 200) { $body = $body.Substring(0, 200) + '...' }
    Say ("[{0}] {1}: HTTP {2} (mong doi {3})  {4}" -f $mark, $name, $res.s, ($want -join '/'), $body) $color
    return $ok
}

function Main {
    Step '1. Kiem tra Docker'
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Say 'Chua cai Docker Desktop. Cai tai https://www.docker.com/products/docker-desktop/ roi chay lai.' 'Red'
        return
    }
    & docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        Say 'Docker Desktop chua chay. Mo Docker Desktop, doi bieu tuong chuyen xanh roi chay lai.' 'Red'
        return
    }
    Say 'Docker dang chay.' 'Green'

    Step '2. Tao file .env'
    if (Test-Path .env) {
        Say 'Da co .env, giu nguyen.'
    } else {
        $envText = Get-Content .env.example -Raw -Encoding UTF8
        $envText = $envText -replace '(?m)^POSTGRES_PASSWORD=.*$', ('POSTGRES_PASSWORD=' + (RandStr 24))
        $envText = $envText -replace '(?m)^DB_PASSWORD=.*$', ('DB_PASSWORD=' + (RandStr 24))
        $envText = $envText -replace '(?m)^JWT_SECRET=.*$', ('JWT_SECRET=' + (RandStr 48))
        [IO.File]::WriteAllText((Join-Path $PSScriptRoot '.env'), $envText)
        Say 'Da tao .env voi mat khau va JWT_SECRET ngau nhien.' 'Green'
    }
    $pgUser = ((Get-Content .env | Where-Object { $_ -match '^POSTGRES_USER=' }) -replace '^POSTGRES_USER=', '').Trim()
    $pgDb = ((Get-Content .env | Where-Object { $_ -match '^POSTGRES_DB=' }) -replace '^POSTGRES_DB=', '').Trim()
    $apiPort = EnvVal 'API_PORT' '8080'
    $dbPort = EnvVal 'DB_PORT' '5432'
    $script:Base = "http://127.0.0.1:$apiPort/api/v1"

    # Cong da bi chuong trinh khac (khong phai container cua project nay) chiem thi dung som, chi ro cach doi.
    $running = (& docker @($Compose + @('ps', '-q')) 2>$null)
    if (-not $running) {
        foreach ($pp in @(@('DB_PORT', $dbPort), @('API_PORT', $apiPort))) {
            $busy = Get-NetTCPConnection -State Listen -LocalPort ([int]$pp[1]) -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($busy) {
                $pname = (Get-Process -Id $busy.OwningProcess -ErrorAction SilentlyContinue).ProcessName
                Say ("Cong {0} ({1}) dang bi '{2}' (PID {3}) chiem. Doi {1} trong .env sang cong trong roi chay lai." -f $pp[1], $pp[0], $pname, $busy.OwningProcess) 'Red'
                return
            }
        }
    }

    Step '3. Dung PostgreSQL va backend (lan dau mat vai phut de tai thu vien)'
    $upArgs = $Compose + @('up', '-d')
    if (-not $SkipBuild) { $upArgs += '--build' }
    if ((Run $upArgs) -ne 0) { Say 'docker compose up that bai, xem log ben tren.' 'Red'; return }

    Say 'Doi backend san sang...'
    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        try {
            $r = Invoke-WebRequest -Uri "http://127.0.0.1:$apiPort/v3/api-docs" -UseBasicParsing -TimeoutSec 5
            if ($r.StatusCode -eq 200) { $ready = $true; break }
        } catch {}
        Start-Sleep -Seconds 5
    }
    if (-not $ready) {
        Say 'Backend khong len sau 5 phut. Log cua api:' 'Red'
        Run ($Compose + @('logs', 'api', '--tail', '80')) | Out-Null
        return
    }
    Say "Backend da san sang: http://127.0.0.1:$apiPort/swagger-ui/index.html" 'Green'

    Step '4. Nap du lieu mau (1000 sinh vien, mat khau password123, dot dang ky OPEN)'
    Run ($Compose + @('cp', 'docker/seed/seed_dev.sql', 'postgres:/tmp/seed_dev.sql')) | Out-Null
    $code = Run ($Compose + @('exec', '-T', 'postgres', 'psql', '-U', $pgUser, '-d', $pgDb,
            '-v', 'pw=password123', '-v', 'students=1000', '-v', 'period_status=OPEN', '-f', '/tmp/seed_dev.sql'))
    if ($code -ne 0) { Say 'Nap du lieu mau that bai.' 'Red'; return }

    Run ($Compose + @('cp', 'load/scripts/reset_enrollment.sql', 'postgres:/tmp/reset_enrollment.sql')) | Out-Null
    Run ($Compose + @('cp', 'docker/verify/invariants.sql', 'postgres:/tmp/invariants.sql')) | Out-Null
    Run ($Compose + @('exec', '-T', 'postgres', 'psql', '-U', $pgUser, '-d', $pgDb, '-f', '/tmp/reset_enrollment.sql')) | Out-Null

    Step '5. Thu luong dang ky bang tay (SV00001)'
    $login = Api 'POST' '/auth/login' '{"code":"SV00001","password":"password123"}' @{}
    if (-not (Expect 'Dang nhap' $login @(200))) { return }
    $token = ($login.b | ConvertFrom-Json).accessToken
    $auth = @{ Authorization = "Bearer $token" }

    $secs = Api 'GET' '/sections?hasSeats=true&limit=5' $null $auth
    Expect 'Xem lop con cho' $secs @(200) | Out-Null
    $sectionId = (($secs.b | ConvertFrom-Json).items | Select-Object -First 1).id
    Say "Chon lop id = $sectionId"

    $key = 'run-local-' + (RandStr 12)
    $h = $auth.Clone(); $h['Idempotency-Key'] = $key
    $body = '{"sectionIds":[' + $sectionId + ']}'
    $e1 = Api 'POST' '/enrollments' $body $h
    Expect 'Dang ky' $e1 @(201) | Out-Null
    $e2 = Api 'POST' '/enrollments' $body $h
    Expect 'Gui lai cung Idempotency-Key' $e2 @(201) | Out-Null
    $replay = "$($e2.h['X-Idempotent-Replay'])"
    $sameBody = ($e1.b -eq $e2.b)
    $c = if ($replay -eq 'true' -and $sameBody) { 'Green' } else { 'Red' }
    Say ("     X-Idempotent-Replay = '{0}', phan hoi giong lan dau = {1}" -f $replay, $sameBody) $c
    $h2 = $auth.Clone(); $h2['Idempotency-Key'] = $key
    $e3 = Api 'POST' '/enrollments' ('{"sectionIds":[' + ($sectionId + 1) + ']}') $h2
    Expect 'Cung key nhung noi dung khac' $e3 @(409) | Out-Null

    $list = Api 'GET' '/enrollments' $null $auth
    Expect 'Xem luot dang ky' $list @(200) | Out-Null
    $enrollmentId = (($e1.b | ConvertFrom-Json).items | Select-Object -First 1).enrollmentId
    $d1 = Api 'DELETE' "/enrollments/$enrollmentId" $null $auth
    Expect 'Huy dang ky' $d1 @(204) | Out-Null
    $d2 = Api 'DELETE' "/enrollments/$enrollmentId" $null $auth
    Expect 'Huy lan hai' $d2 @(404) | Out-Null

    Step '6. Kiem tra bat bien sau khi thu tay'
    Run ($Compose + @('exec', '-T', 'postgres', 'psql', '-U', $pgUser, '-d', $pgDb, '-f', '/tmp/invariants.sql')) | Out-Null

    if ($SkipLoad) { return }

    Step "7. Thu tai rieng luong dang ky: $Vus VU, ramp $Ramp, giu $Hold"
    Run ($Compose + @('exec', '-T', 'postgres', 'psql', '-U', $pgUser, '-d', $pgDb, '-f', '/tmp/reset_enrollment.sql')) | Out-Null
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'load\results') | Out-Null
    if (Get-Command k6 -ErrorAction SilentlyContinue) {
        Say '> k6 (cai tren may)' 'DarkGray'
        $out = & k6 run -e "BASE_URL=$Base" -e "VUS=$Vus" -e "RAMP=$Ramp" -e "HOLD=$Hold" `
            --summary-export "load\results\enroll_local_$stamp.json" load\k6\enroll_only.js 2>&1 | ForEach-Object { "$_" }
        $out | Out-Host; $out | Out-File -FilePath $Log -Append -Encoding utf8
    } else {
        Say 'Khong thay k6 tren may, chay k6 bang Docker (image grafana/k6).' 'Yellow'
        $loadDir = Join-Path $PSScriptRoot 'load'
        $net = ((Split-Path $PSScriptRoot -Leaf).ToLower() -replace '[^a-z0-9_-]', '') + '_default'
        Run @('run', '--rm', '--network', $net, '-v', "${loadDir}:/load", 'grafana/k6', 'run',
            '-e', 'BASE_URL=http://api:8080/api/v1', '-e', "VUS=$Vus", '-e', "RAMP=$Ramp", '-e', "HOLD=$Hold",
            '--summary-export', "/load/results/enroll_local_$stamp.json", '/load/k6/enroll_only.js') | Out-Null
    }

    Step '8. Kiem tra bat bien sau tai'
    Run ($Compose + @('exec', '-T', 'postgres', 'psql', '-U', $pgUser, '-d', $pgDb, '-f', '/tmp/invariants.sql')) | Out-Null
}

Main
Step 'Xong'
Say "Log day du: $Log"
Say 'He thong van dang chay. Muon tat: docker compose -f docker-compose.yml -f docker-compose.local.yml down'
