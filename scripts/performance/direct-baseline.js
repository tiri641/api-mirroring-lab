import http from 'k6/http';
import { check } from 'k6';
import { Counter, Trend } from 'k6/metrics';
import { randomBytes } from 'k6/crypto';

function randomUUID() {
  const bytes = new Uint8Array(randomBytes(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

// Local direct baseline only. Supply synthetic credentials through the environment.
export const options = {
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(95)', 'p(99)'],
  scenarios: {
    warmup: { executor: 'constant-vus', vus: 1, duration: '2m', exec: 'warmup' },
    measured: { executor: 'constant-vus', vus: 1, duration: '2m', startTime: '2m', exec: 'measure' },
  },
  thresholds: { baseline_success: ['count>=1000'] },
};
const success = new Counter('baseline_success');
const failures = new Counter('baseline_failure');
const latency = new Trend('baseline_success_duration', true);

function request() {
  return http.get(`${__ENV.SERVICE_B_BASE_URL}/users`, {
    headers: { Authorization: `Bearer ${__ENV.SERVICE_B_TOKEN}`, 'X-Request-ID': randomUUID() },
    redirects: 0,
  });
}
export function warmup() { request(); }
export function measure() {
  const response = request();
  if (check(response, { 'status is 200': (r) => r.status === 200 })) {
    success.add(1);
    latency.add(response.timings.duration);
  } else failures.add(1);
}
