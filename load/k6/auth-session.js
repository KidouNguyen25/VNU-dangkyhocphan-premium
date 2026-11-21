import http from 'k6/http';
import { Trend, Rate, Counter } from 'k6/metrics';

const loginDuration = new Trend('login_duration_ms', true);
const successDuration = new Trend('login_success_duration_ms', true);
const loginErrors = new Rate('login_error_rate');
const loginRejected = new Rate('login_rejected_rate');
const loginSuccesses = new Counter('login_successes');

// Module state is isolated per VU. No token or password is written to logs.
export class AuthSession {
  constructor() {
    this.token = '';
    this.expiresAt = 0;
    this.retryAt = 0;
    this.failures = 0;
  }

  invalidate() { this.token = ''; this.expiresAt = 0; }

  tokenFor(baseUrl, account, password, forceLogin = false) {
    if (!forceLogin && this.token && Date.now() < this.expiresAt) return this.token;
    if (Date.now() < this.retryAt) return '';
    const started = Date.now();
    const res = http.post(`${baseUrl}/auth/login`, JSON.stringify({ code: account.code, password }), {
      headers: { 'Content-Type': 'application/json' },
    });
    const elapsed = Date.now() - started;
    loginDuration.add(elapsed);
    let body;
    try { body = res.json(); } catch (_) { body = null; }
    const success = res.status === 200 && body && typeof body.accessToken === 'string'
      && body.accessToken.length > 0 && Number(body.expiresIn) > 0;
    loginErrors.add(!success);
    loginRejected.add(res.status === 429 || res.status === 503);
    if (success) {
      this.token = body.accessToken;
      this.expiresAt = started + Math.max(1, Number(body.expiresIn) * 1000 - 5000);
      this.retryAt = 0;
      this.failures = 0;
      successDuration.add(elapsed);
      loginSuccesses.add(1);
      return this.token;
    }
    this.invalidate();
    this.failures += 1;
    const retryAfter = Number(res.headers['Retry-After']) || 0;
    const backoff = Math.min(30000, 1000 * Math.pow(2, Math.min(this.failures - 1, 5)));
    this.retryAt = Date.now() + Math.max(retryAfter * 1000, backoff) + Math.random() * 1000;
    return '';
  }
}
