// Kịch bản đo riêng luồng đăng ký học phần (pha 2).
// Khác full_scenario.js: mỗi VU chỉ đăng nhập MỘT lần rồi dùng lại JWT,
// nên số đo phản ánh luồng xem lớp -> đăng ký -> hủy, không bị bcrypt làm nhiễu.
// error_rate được ghi cho MỌI request (0 hoặc 1), nên là tỷ lệ thật.
//
// Chạy:
//   k6 run -e BASE_URL=http://localhost:8080/api/v1 -e VUS=100 load/k6/enroll_only.js
// Tham số: VUS, RAMP (mặc định 30s), HOLD (60s), SECTIONS_LIMIT (10),
//          STUDENT_PASSWORD, STUDENTS, ACCOUNT_OFFSET, ACCOUNT_LIMIT.
// STUDENTS: nếu đặt, k6 tự sinh mã SV00001..SV<STUDENTS> (khớp seed_dev.sql với
// -v students=<STUDENTS>) thay vì đọc accounts.json (chỉ có 1000 mã). Cần
// STUDENTS >= VUS để mỗi VU có tài khoản riêng; nếu ít hơn, nhiều VU dùng chung
// một tài khoản và tranh khóa tài khoản với nhau.

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend, Rate, Counter } from 'k6/metrics';
import { SharedArray } from 'k6/data';

const sectionsDuration = new Trend('sections_duration_ms', true);
const enrollDuration = new Trend('enroll_duration_ms', true);
const cancelDuration = new Trend('cancel_duration_ms', true);
const errorRate = new Rate('error_rate');
const enrollOk = new Counter('enroll_201');
const enrollBusiness = new Counter('enroll_409_422');
const idempotentReplays = new Counter('idempotent_replays');

const STUDENTS = parseInt(__ENV.STUDENTS || '0', 10);
const accounts = STUDENTS > 0
  ? null
  : new SharedArray('accounts', function () {
      return JSON.parse(open('./accounts.json'));
    });
const ACCOUNT_COUNT = STUDENTS > 0 ? STUDENTS : accounts.length;

function accountAt(i) {
  if (STUDENTS > 0) return { code: 'SV' + String(i + 1).padStart(5, '0') };
  return accounts[i] || accounts[0];
}

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080/api/v1';
const PASSWORD = __ENV.STUDENT_PASSWORD || 'password123';
const TARGET_VUS = parseInt(__ENV.VUS || '100', 10);
const RAMP = __ENV.RAMP || '30s';
const HOLD = __ENV.HOLD || '60s';
const SECTIONS_LIMIT = parseInt(__ENV.SECTIONS_LIMIT || '10', 10);
const OFFSET = parseInt(__ENV.ACCOUNT_OFFSET || '0', 10);
const LIMIT = parseInt(__ENV.ACCOUNT_LIMIT || String(ACCOUNT_COUNT), 10);

export const options = {
  scenarios: {
    dkhp_enroll: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: RAMP, target: TARGET_VUS },
        { duration: HOLD, target: TARGET_VUS },
        { duration: RAMP, target: 0 },
      ],
      gracefulRampDown: '10s',
    },
  },
  thresholds: {
    // Chỉ tính các request của luồng đăng ký, bỏ request đăng nhập.
    'http_req_duration{flow:enroll}': ['p(95)<3000', 'p(99)<5000'],
    error_rate: ['rate<0.10'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

// Biến theo từng VU: đăng nhập một lần, dùng lại token.
let token = null;

function record(ok) {
  errorRate.add(ok ? 0 : 1);
}

function login(account) {
  const res = http.post(
    `${BASE_URL}/auth/login`,
    JSON.stringify({ code: account.code, password: PASSWORD }),
    { headers: { 'Content-Type': 'application/json' }, tags: { flow: 'login' } }
  );
  if (res.status !== 200) return null;
  try {
    return JSON.parse(res.body).accessToken;
  } catch (e) {
    return null;
  }
}

export default function () {
  const account = accountAt((OFFSET + (__VU - 1)) % LIMIT);

  if (!token) {
    token = login(account);
    if (!token) {
      sleep(1);
      return;
    }
  }

  const auth = {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`,
  };
  const tags = { flow: 'enroll' };

  // 1. Xem danh sách lớp còn chỗ
  const t0 = Date.now();
  const sectionsRes = http.get(`${BASE_URL}/sections?hasSeats=true&limit=${SECTIONS_LIMIT}`, { headers: auth, tags });
  sectionsDuration.add(Date.now() - t0);
  record(sectionsRes.status === 200 || sectionsRes.status === 304);
  if (sectionsRes.status === 401) {
    token = null; // token hết hạn, đăng nhập lại ở vòng sau
    return;
  }

  let sectionId = 1;
  try {
    const items = JSON.parse(sectionsRes.body).items || [];
    if (items.length > 0) sectionId = items[Math.floor(Math.random() * items.length)].id;
  } catch (e) {
    // giữ id mặc định
  }

  // 2. Đăng ký với Idempotency-Key
  const ikey = `k6e-${account.code}-${Date.now()}-${Math.floor(Math.random() * 100000)}`;
  const t1 = Date.now();
  const enrollRes = http.post(
    `${BASE_URL}/enrollments`,
    JSON.stringify({ sectionIds: [sectionId] }),
    { headers: Object.assign({ 'Idempotency-Key': ikey }, auth), tags }
  );
  enrollDuration.add(Date.now() - t1);
  if (enrollRes.headers['X-Idempotent-Replay'] === 'true') idempotentReplays.add(1);

  let enrollmentId = null;
  if (enrollRes.status === 201) {
    enrollOk.add(1);
    record(true);
    try {
      const items = JSON.parse(enrollRes.body).items || [];
      if (items.length > 0) enrollmentId = items[0].enrollmentId;
    } catch (e) {}
  } else if (enrollRes.status === 409 || enrollRes.status === 422) {
    // Kết quả nghiệp vụ hợp lệ khi tranh chấp (lớp đầy, trùng môn, trùng ca...)
    enrollBusiness.add(1);
    record(true);
  } else {
    record(false);
  }

  // 3. Hủy để hoàn chỗ
  if (enrollmentId) {
    sleep(1);
    const t2 = Date.now();
    // Tag name cố định: mỗi enrollmentId khác nhau sẽ tạo một chuỗi số đo riêng trong k6,
    // ở 10000 VU lên hàng trăm nghìn chuỗi và làm k6 tốn bộ nhớ.
    const cancelRes = http.del(`${BASE_URL}/enrollments/${enrollmentId}`, null,
      { headers: auth, tags: Object.assign({ name: `${BASE_URL}/enrollments/{id}` }, tags) });
    cancelDuration.add(Date.now() - t2);
    const ok = check(cancelRes, { 'cancel 204': (r) => r.status === 204 });
    record(ok);
  }

  sleep(1);
}
