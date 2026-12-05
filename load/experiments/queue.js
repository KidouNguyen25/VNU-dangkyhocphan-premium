const queueEnabled = __ENV.ENROLLMENT_QUEUE === '1';
const enrollOk = new Counter('enrollment_committed');
const enrollFull = new Counter('enrollment_section_full');
const enrollBusy = new Counter('enrollment_queue_full');
const enrollErrors = new Counter('enrollment_logical_errors');
const enrollAttempts = new Counter('enrollment_attempts');

function submitEnrollment(sectionId, params) {
  if (!queueEnabled) {
    const r = http.post(BASE_URL + '/enrollments', JSON.stringify({sectionIds: [sectionId]}), params);
    return {status: r.status, body: r.body, headers: r.headers};
  }
  const r = http.post(BASE_URL + '/enrollments/queue', JSON.stringify({sectionId}), params);
  if (r.status !== 202) return {status: r.status, body: r.body, headers: r.headers};
  const target = r.json('statusUrl');
  const end = Date.now() + 30000;
  const origin = BASE_URL.replace(/\/api\/v1$/, '');
  const pollParams = {
    headers: { Authorization: params.headers.Authorization },
    tags: { name: 'GET /enrollments/queue/:id' },
    timeout: '5s',
  };
  while (Date.now() < end) {
    sleep(0.25);
    const state = http.get(origin + target, pollParams);
    if (state.status === 202) continue;
    if (state.status !== 200) return {status: state.status, body: state.body, headers: state.headers};
    const payload = state.json();
    return {status: payload.status, body: JSON.stringify(payload.body),
            headers: {'X-Idempotent-Replay': String(payload.replayed)}};
  }
  return {status: 408, body: '', headers: {}};
}
