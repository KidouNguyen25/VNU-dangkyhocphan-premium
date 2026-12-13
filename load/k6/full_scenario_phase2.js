import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend, Rate, Counter } from 'k6/metrics';
import { SharedArray } from 'k6/data';
import { AuthSession } from './auth-session.js';

const enrollDuration = new Trend('enroll_duration_ms');
const cancelDuration = new Trend('cancel_duration_ms');
const errorRate = new Rate('error_rate');
const idempotentReplays = new Counter('idempotent_replays');

const accounts = new SharedArray('accounts', function () {
  return JSON.parse(open('./accounts.json'));
});

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080/api/v1';
const PASSWORD = __ENV.STUDENT_PASSWORD || 'password123';
const TARGET_VUS = parseInt(__ENV.VUS || '1000', 10);
const OFFSET = parseInt(__ENV.ACCOUNT_OFFSET || '0', 10);
const LIMIT = parseInt(__ENV.ACCOUNT_LIMIT || String(TARGET_VUS), 10);
const LOGIN_EVERY_ITERATION = __ENV.LOGIN_EVERY_ITERATION === 'true';
if (!Number.isInteger(TARGET_VUS) || TARGET_VUS < 1 || !Number.isInteger(OFFSET) || OFFSET < 0
    || !Number.isInteger(LIMIT) || LIMIT < TARGET_VUS || accounts.length < OFFSET + LIMIT) {
  throw new Error('Cần đủ tài khoản riêng: ACCOUNT_LIMIT >= VUS và accounts.length >= ACCOUNT_OFFSET + ACCOUNT_LIMIT');
}
const session = new AuthSession();

function recordResponse(res, allowed) {
  const success = allowed.includes(res.status);
  errorRate.add(!success);
  if (res.status === 401) session.invalidate();
  return success;
}

export const options = {
  scenarios: {
    dkhp_full: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '30s', target: TARGET_VUS },
        { duration: '60s', target: TARGET_VUS },
        { duration: '30s', target: 0 },
      ],
      gracefulRampDown: '10s',
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<3000', 'p(99)<5000'],
    error_rate: ['rate<0.10'],
    login_error_rate: ['rate<0.05'],
    login_rejected_rate: ['rate<0.01'],
    login_success_duration_ms: ['p(95)<2000'],
    login_successes: ['count>0'],
  },
};

export default function () {
  const accountIndex = OFFSET + ((__VU - 1) % LIMIT);
  const account = accounts[accountIndex];

  // 1. Đăng nhập
  const token = session.tokenFor(BASE_URL, account, PASSWORD, LOGIN_EVERY_ITERATION);
  if (!token) {
    sleep(1);
    return;
  }

  const authHeaders = {
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
  };

  // 2. Tra cứu đợt mở
  if (!recordResponse(http.get(`${BASE_URL}/registration`, authHeaders), [200])) return;

  // 3. Tra cứu danh sách lớp
  const sectionsRes = http.get(`${BASE_URL}/sections?hasSeats=true&limit=10`, authHeaders);
  if (!recordResponse(sectionsRes, [200])) return;
  let sectionId = 1;
  try {
    const data = JSON.parse(sectionsRes.body);
    if (data.items && data.items.length > 0) {
      const idx = Math.floor(Math.random() * data.items.length);
      sectionId = data.items[idx].id;
    }
  } catch (e) {
    // fallback id
  }

  // 4. Đăng ký học phần (Idempotency-Key)
  const ikey = `k6-${account.code}-${Date.now()}-${Math.floor(Math.random() * 100000)}`;
  const enrollPayload = JSON.stringify({ sectionIds: [sectionId] });
  const enrollParams = {
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
      'Idempotency-Key': ikey,
    },
  };

  const enrollStart = Date.now();
  const enrollRes = http.post(`${BASE_URL}/enrollments`, enrollPayload, enrollParams);
  enrollDuration.add(Date.now() - enrollStart);
  recordResponse(enrollRes, [201, 409, 422]);

  if (enrollRes.headers['X-Idempotent-Replay'] === 'true') {
    idempotentReplays.add(1);
  }

  let enrollmentId = null;
  if (enrollRes.status === 201) {
    try {
      const enrollData = JSON.parse(enrollRes.body);
      if (enrollData.items && enrollData.items.length > 0) {
        enrollmentId = enrollData.items[0].enrollmentId;
      }
    } catch (e) {}
  }

  // 5. Hủy đăng ký nếu đăng ký thành công để hoàn trả chỗ
  if (enrollmentId) {
    sleep(1);
    const cancelStart = Date.now();
    const cancelRes = http.del(`${BASE_URL}/enrollments/${enrollmentId}`, null, authHeaders);
    cancelDuration.add(Date.now() - cancelStart);
    recordResponse(cancelRes, [204]);
    check(cancelRes, { 'cancel status is 204': (r) => r.status === 204 });
  }

  sleep(1);
}
