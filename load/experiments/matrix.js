import http from 'k6/http';
import { randomSeed, sleep } from 'k6';
import { SharedArray } from 'k6/data';
import { Counter, Trend } from 'k6/metrics';
import { AuthSession } from './auth-session.js';
import { submitEnrollment } from './matrix-queue.js';

const accounts = new SharedArray('accounts', () => JSON.parse(open('./accounts.json')));
const preissued = __ENV.PRELOGIN === '1'
  ? new SharedArray('preissued', () => JSON.parse(open('./preissued.json'))) : [];
const vus = Number(__ENV.VUS);
const session = new AuthSession();
const url = __ENV.BASE_URL;
const password = __ENV.STUDENT_PASSWORD;
const metrics = {
  attempts: new Counter('enrollment_attempts'),
  committed: new Counter('enrollment_committed'),
  replayed: new Counter('enrollment_replayed'),
  logical: new Counter('logical_requests'),
  errors: new Counter('logical_errors'),
  busy: new Counter('bcrypt_busy'),
  rejected: new Counter('status_429'),
  queuedRejected: new Counter('queue_429'),
  timeout: new Counter('timeout'),
  firstLogin: new Counter('vus_authenticated'),
  enroll: new Trend('enrollment_ms', true),
};
let authenticated = false;
let counter = 0;

if (!Number.isInteger(vus) || vus < 1 || accounts.length < vus ||
    (__ENV.PRELOGIN === '1' && preissued.length !== vus)) {
  throw new Error('The profile requires a distinct fixture account for every VU.');
}

export const options = {
  scenarios: { registration: {
    executor: 'ramping-vus', startVUs: 0, gracefulRampDown: '10s', gracefulStop: '10s',
    stages: [
      { duration: __ENV.RAMP, target: vus },
      { duration: __ENV.HOLD, target: vus },
      { duration: __ENV.RAMP, target: 0 },
    ],
  } },
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
  systemTags: ['status', 'method', 'name', 'scenario'],
};

function json(response) {
  try { return JSON.parse(response.body); } catch (_) { return null; }
}

function observe(response, allowed) {
  if (!response) return false;
  const status = response.status;
  metrics.logical.add(1);
  const success = allowed.includes(status);
  metrics.errors.add(success ? 0 : 1);
  if (status === 401) session.invalidate();
  if (status === 429) metrics.rejected.add(1);
  if (status === 503 && json(response)?.code === 'BCRYPT_BUSY') metrics.busy.add(1);
  if (status === 0 || status === 408) metrics.timeout.add(1);
  return success;
}

export default function () {
  if (counter === 0) randomSeed(Number(__ENV.SEED) + __VU);
  const account = accounts[__VU - 1];
  if (!account) throw new Error('VU outside the assigned fixture.');
  counter += 1;
  const token = preissued[__VU - 1] ||
    session.tokenFor(url, account, password, __ENV.LOGIN_EVERY_ITERATION === 'true');
  if (!preissued.length) {
    if (session.lastResponse) observe(session.lastResponse, [200]);
    if (!token && session.lastResponse?.status === 200) metrics.errors.add(1);
  }
  if (!token) { sleep(1); return; }
  if (!authenticated) {
    metrics.firstLogin.add(1);
    authenticated = true;
  }
  const headers = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' };
  if (!observe(http.get(url + '/registration', { headers }), [200])) return;
  const sections = http.get(url + '/sections?hasSeats=true&limit=10', { headers });
  if (!observe(sections, [200])) return;
  const items = json(sections)?.items;
  const section = __ENV.HOT_SECTION === '1' ? 1 :
    items?.length ? items[Math.floor(Math.random() * items.length)].id : 1;

  const started = Date.now();
  metrics.attempts.add(1);
  const result = submitEnrollment(section, {
    headers: { ...headers, 'Idempotency-Key': `matrix-${__VU}-${counter}` },
  });
  metrics.enroll.add(Date.now() - started);
  const payload = json(result);
  const enrollmentId = payload?.items?.[0]?.enrollmentId;
  observe(result, result.status === 201 && !enrollmentId ? [409, 422] : [201, 409, 422]);
  if (result.status === 429 && payload?.code === 'ENROLLMENT_QUEUE_FULL') metrics.queuedRejected.add(1);
  if (result.headers?.['X-Idempotent-Replay'] === 'true') metrics.replayed.add(1);
  if (result.status === 201 && enrollmentId) {
    metrics.committed.add(1);
    sleep(1);
    observe(http.del(`${url}/enrollments/${enrollmentId}`, null, {
      headers, tags: { name: 'DELETE /enrollments/:id' },
    }), [204]);
  }
  sleep(1);
}
