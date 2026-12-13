const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function environment(env = {}, vu = 1) {
  let now = 10000;
  const metrics = {};
  class Metric {
    constructor(name) { this.values = metrics[name] ||= []; }
    add(value) { this.values.push(value); }
  }
  const calls = [];
  const context = vm.createContext({
    Trend: Metric, Rate: Metric, Counter: Metric, __ENV: env, __VU: vu,
    Date: { now: () => now }, Math: Object.assign(Object.create(Math), { random: () => 0 }),
    http: { post(url, body) {
      calls.push({ url, body: JSON.parse(body) });
      return context.nextResponse || { status: 200, headers: {}, json: () => ({ accessToken: 'jwt', expiresIn: 60 }) };
    } },
    check: (res, checks) => Object.values(checks).every(fn => fn(res)), sleep() {},
    SharedArray: function (_, loader) { return loader(); },
    open: () => JSON.stringify(Array.from({ length: 1000 }, (_, i) => ({ code: `SV${i + 1}` }))),
  });
  const source = fs.readFileSync(path.join(__dirname, '../k6/auth-session.js'), 'utf8')
    .replace(/^import .*;\r?\n/gm, '').replace('export class AuthSession', 'class AuthSession');
  vm.runInContext(source + '\nglobalThis.Session = AuthSession;', context);
  return { context, calls, metrics, advance(ms) { now += ms; } };
}

test('reuses JWT, refreshes before expiry, supports invalidation and baseline mode', () => {
  const e = environment();
  const session = new e.context.Session();
  const login = (force = false) => session.tokenFor('/api', { code: 'SV1' }, 'pw', force);
  assert.equal(login(), 'jwt');
  assert.equal(login(), 'jwt');
  assert.equal(e.calls.length, 1);
  e.advance(55000);
  login();
  assert.equal(e.calls.length, 2);
  session.invalidate(); login(); login(true);
  assert.equal(e.calls.length, 4);
  assert.deepEqual(e.metrics.login_error_rate, [false, false, false, false]);
});

test('overload respects Retry-After and does not count a rejection as successful login', () => {
  const e = environment();
  e.context.nextResponse = { status: 503, headers: { 'Retry-After': '3' }, json: () => ({ code: 'LOGIN_BUSY' }) };
  const session = new e.context.Session();
  const login = () => session.tokenFor('/api', { code: 'SV1' }, 'pw');
  assert.equal(login(), '');
  login(); e.advance(2999); login();
  assert.equal(e.calls.length, 1);
  e.advance(1); delete e.context.nextResponse;
  assert.equal(login(), 'jwt');
  assert.deepEqual(e.metrics.login_rejected_rate, [true, false]);
  assert.deepEqual(e.metrics.login_successes, [1]);
});

test('a malformed 200 response is a failed login', () => {
  const e = environment();
  e.context.nextResponse = { status: 200, headers: {}, json: () => ({ accessToken: '', expiresIn: 60 }) };
  assert.equal(new e.context.Session().tokenFor('/api', { code: 'SV1' }, 'pw'), '');
  assert.deepEqual(e.metrics.login_error_rate, [true]);
  assert.deepEqual(e.metrics.login_successes, []);
});

test('full scenario preserves account offset and records successes in error denominator', () => {
  const e = environment({ VUS: '500', ACCOUNT_OFFSET: '500', ACCOUNT_LIMIT: '500' });
  const http = e.context.http;
  const post = http.post;
  http.post = (url, body, params) => url.endsWith('/auth/login') ? post(url, body, params)
    : { status: 409, headers: {} };
  http.get = () => ({ status: 200, body: JSON.stringify({ items: [{ id: 1 }] }) });
  const source = fs.readFileSync(path.join(__dirname, '../k6/full_scenario_phase2.js'), 'utf8')
    .replace(/^import .*;\r?\n/gm, '').replace('export const options', 'const options')
    .replace('export default function', 'function runIteration');
  vm.runInContext(source + '\nrunIteration(); runIteration();', e.context);
  assert.equal(e.calls.length, 1);
  assert.equal(e.calls[0].body.code, 'SV501');
  assert.deepEqual(e.metrics.error_rate, [false, false, false, false, false, false]);
});

test('full scenario refuses to silently share accounts when dataset is too small', () => {
  const e = environment({ VUS: '10000' });
  const source = fs.readFileSync(path.join(__dirname, '../k6/full_scenario_phase2.js'), 'utf8')
    .replace(/^import .*;\r?\n/gm, '').replace('export const options', 'const options')
    .replace('export default function', 'function runIteration');
  assert.throws(() => vm.runInContext(source, e.context), /Cần đủ tài khoản/);
});

test('401 from a protected operation clears JWT and next iteration authenticates again', () => {
  const e = environment({ VUS: '1' });
  const post = e.context.http.post;
  e.context.http.post = (url, body, params) => url.endsWith('/auth/login') ? post(url, body, params)
    : { status: 409, headers: {} };
  let expired = true;
  e.context.http.get = url => {
    if (url.includes('/sections') && expired) {
      expired = false;
      return { status: 401 };
    }
    return { status: 200, body: JSON.stringify({ items: [{ id: 1 }] }) };
  };
  const source = fs.readFileSync(path.join(__dirname, '../k6/full_scenario_phase2.js'), 'utf8')
    .replace(/^import .*;\r?\n/gm, '').replace('export const options', 'const options')
    .replace('export default function', 'function runIteration');
  vm.runInContext(source + '\nrunIteration(); runIteration();', e.context);
  assert.equal(e.calls.length, 2);
  assert.deepEqual(e.metrics.error_rate, [false, true, false, false, false]);
});
