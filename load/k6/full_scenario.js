import execution from 'k6/execution';
import http from 'k6/http';
import { sleep } from 'k6';
import { Trend, Rate, Counter } from 'k6/metrics';
import { SharedArray } from 'k6/data';

const loginDuration = new Trend('login_duration_ms', true);
const enrollDuration = new Trend('enroll_duration_ms', true);
const cancelDuration = new Trend('cancel_duration_ms', true);
const errorRate = new Rate('error_rate');
const replays = new Counter('idempotent_replays');
const attempts = new Counter('registration_attempts');
const accepted = new Counter('login_success');
const overload = new Counter('login_overload');
const loginErrors = new Counter('login_errors');
const completed = new Counter('registrations_completed');
const rejected = new Counter('business_rejections');
const base = __ENV.BASE_URL || 'http://localhost:8080/api/v1';
const mode = __ENV.MODE || 'full';
const d6 = mode === 'd6';
const storm = ['preauth','mixed','hot-storm','spread-storm'].includes(mode);
const once = d6 || storm;
const vus = d6 ? 10000 : Number(__ENV.VUS || (storm ? 10000 : 1000));
const prepared = mode === 'mixed' ? Math.floor(vus * .8) : vus;
const offset = Number(__ENV.ACCOUNT_OFFSET || 0);
const size = Number(__ENV.BATCH_SIZE || 3);
const accounts = new SharedArray('accounts', () => JSON.parse(open('./accounts.json')));
const tokens = __ENV.TOKENS ? new SharedArray('tokens', () => JSON.parse(open(__ENV.TOKENS))) : [];
const modes = ['full', 'login', 'read', 'single', 'hot', 'distributed', 'batch', 'replay', 'd6', 'queue'];
if (storm && tokens.length < offset + prepared) throw Error('Missing pre-login tokens');
if (![vus, offset].every(Number.isInteger) || vus < 1 || offset < 0) throw Error('Invalid VUS or ACCOUNT_OFFSET');
if ((!modes.includes(mode) && !storm && mode !== 'login-wave') || ![3, 5, 10].includes(size)) throw Error('Invalid MODE or BATCH_SIZE');
if (tokens.length && tokens.length < offset + prepared) throw Error('Supply one token per VU');
if (d6 && tokens.length) throw Error('D6 includes login');
if (vus > Number(__ENV.ACCOUNT_LIMIT || vus)) throw Error('Need one independent account per VU');

export const options = {
  scenarios: { dkhp_full: mode === 'login-wave'
    ? { executor: 'constant-arrival-rate', rate: vus, timeUnit: __ENV.WAVE || '30s',
        duration: __ENV.WAVE || '30s', preAllocatedVUs: Math.min(200, vus), maxVUs: Math.min(vus, Number(__ENV.WAVE_MAX_VUS || 400)) }
    : once
    ? { executor: 'per-vu-iterations', vus, iterations: 1, maxDuration: '30m' }
    : { executor: 'ramping-vus', startVUs: 0, stages: [
      { duration: __ENV.RAMP || '30s', target: vus },
      { duration: __ENV.HOLD || '60s', target: vus },
      { duration: __ENV.RAMP || '30s', target: 0 },
    ], gracefulRampDown: '10s' } },
  thresholds: {
    http_req_duration: ['p(95)<3000', 'p(99)<5000'],
    error_rate: ['rate<0.01'],
    ...(mode === 'login-wave' ? { http_reqs: ['count==' + vus], login_success: ['count==' + vus] } : {}),
    ...(once ? { registration_attempts: ['count==' + vus], iterations: ['count==' + vus] } : {}),
    ...(d6 || mode === 'preauth' ? { http_reqs: ['count==' + (5 * vus)] } : {}),
  },
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(95)', 'p(99)'],
};

let token;
let sequence = 0;
const run = __ENV.RUN_ID || String(Date.now());
function parse(res) {
  try { return res.json(); } catch (_) { return null; }
}
function record(ok, operation) {
  errorRate.add(!ok, { operation });
  return ok;
}
function authenticate(code) {
  const r = http.post(base + '/auth/login', JSON.stringify({ code, password: __ENV.STUDENT_PASSWORD || 'password123' }),
    { headers: { 'Content-Type': 'application/json' } });
  loginDuration.add(r.timings.duration);
  const body = parse(r);
  if (record(r.status === 200 && !!body && !!body.accessToken, 'login')) {
    accepted.add(1);
    return body.accessToken;
  }
  loginErrors.add(1, { status: String(r.status) });
  if (r.status === 503 || r.status === 429) overload.add(1);
}
function read(path, params) {
  const r = http.get(base + path, params);
  const body = parse(r);
  return record(r.status === 200 && !!body, path) ? body : null;
}
function register(ids, headers) {
  attempts.add(1);
  const start = Date.now();
  const queue = mode === 'queue';
  const payload = queue ? { sectionId: ids[0] } : { sectionIds: ids };
  let r = http.post(base + '/enrollments' + (queue ? '/queue' : ''), JSON.stringify(payload), { headers });
  if (queue) {
    const location = r.headers.Location;
    if (!record(r.status === 202 && /^\/api\/v1\/enrollments\/queue\/[a-f0-9-]+$/.test(location), 'submit')) return;
    while (Date.now() - start < 60000) {
      sleep(0.25);
      r = http.get(base + location.slice('/api/v1'.length), { headers, tags: { name: 'ticket' } });
      if (r.status !== 202) {
        const ticket = parse(r);
        if (r.status !== 200 || !ticket) { record(false, 'poll'); return; }
        r = { status: ticket.status, json: () => ticket.body,
          headers: { 'X-Idempotent-Replay': String(ticket.replayed) } };
        break;
      }
      record(true, 'poll');
    }
  }
  enrollDuration.add(Date.now() - start);
  const body = parse(r);
  const conflict = body && ((r.status === 409 && ['SECTION_FULL','COURSE_ALREADY_ENROLLED','SECTION_ALREADY_ENROLLED'].includes(body.code))
    || (r.status === 422 && ['SESSION_CONFLICT','CREDIT_LIMIT_EXCEEDED'].includes(body.code)));
  const ok = r.status === 201 && body && Array.isArray(body.items) && body.items.length === ids.length
    && body.items.every(item => item.enrollmentId > 0);
  if (!record(!!(ok || conflict), 'enroll')) return;
  if (conflict) rejected.add(1, { reason: body.code });
  if (r.headers['X-Idempotent-Replay'] === 'true') replays.add(1);
  else if (ok) completed.add(1);
  if (mode === 'replay') {
    const again = http.post(base + '/enrollments', JSON.stringify({ sectionIds: ids }), { headers });
    const equal = again.status === r.status && again.body === r.body && again.headers['X-Idempotent-Replay'] === 'true';
    if (record(equal, 'replay')) replays.add(1);
  }
  return ok ? body.items : [];
}

export default function () {
  const index = offset + (mode === 'login-wave' ? execution.scenario.iterationInTest : __VU - 1);
  // k6 can schedule an extra iteration exactly on the arrival window boundary.
  if (mode === 'login-wave' && index >= offset + vus) return;
  const code = accounts[index] ? accounts[index].code : 'SV' + String(index + 1).padStart(5, '0');
  if (mode === 'login' || mode === 'login-wave') { authenticate(code); return; }
  const preissued = index < offset + prepared && tokens[index];
  if (storm && index < offset + prepared && !preissued) throw Error('Missing token');
  if (!token) token = preissued || authenticate(code);
  if (!token) { sleep(1); return; }
  const headers = { 'Content-Type': 'application/json', Authorization: 'Bearer ' + token };
  const params = { headers };
  let ids = [1];
  if (storm && preissued && mode !== 'hot-storm' && mode !== 'spread-storm') read('/me', params);
  if (mode === 'full' || mode === 'read' || d6 || mode === 'preauth' || mode === 'mixed') {
    read('/registration', params);
    const page = read('/sections?limit=100', params);
    if (mode === 'read') {
      read('/me', params);
      read('/enrollments', params);
      return;
    }
    if (!page || !page.items || !page.items.length) throw Error('Expected a populated fixture');
    ids = [page.items[(index + __ITER) % page.items.length].id];
  } else if (mode === 'spread-storm') {
    const width = __ENV.WIDTH === '5' ? 5 : 1;
    const group = __ENV.SKEW === '1' && index % 5 !== 0 ? 0 : index % 100;
    ids = Array.from({length: width}, (_, i) => 20001 + group * 5 + (i + Math.floor(index / 100)) % 5);
  } else if (mode === 'batch') {
    ids = Array.from({ length: size }, (_, i) => 10001 + i);
  } else if (mode !== 'hot' && mode !== 'hot-storm' && mode !== 'queue') {
    ids = [1 + (index + (mode === 'distributed' ? __ITER : 0)) % 36];
  }
  const items = register(ids, { ...headers, 'Idempotency-Key': run + '-' + code + '-' + (++sequence) });
  if (mode === 'hot-storm' || mode === 'spread-storm') return;
  if (mode === 'full') sleep(1);
  if (items && items.length) {
    for (const item of items) {
      const r = http.del(base + '/enrollments/' + item.enrollmentId, null, { headers, tags: { name: 'cancel' } });
      cancelDuration.add(r.timings.duration);
      record(r.status === 204, 'cancel');
    }
  } else if (once) read('/enrollments', params);
  if (mode === 'full') sleep(1);
}
