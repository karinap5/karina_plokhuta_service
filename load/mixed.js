// k6 0.55.0; open HTTP-rate profile, with a separate closed-model diagnostic.
// Warmup is a separate invocation. Reset karina_plokhuta_load before each stage.
import http from 'k6/http';
import { check, sleep } from 'k6';
import exec from 'k6/execution';
import { Counter, Rate, Trend } from 'k6/metrics';
import { SharedArray } from 'k6/data';

const MODE = __ENV.MODE || 'open';
const RPS = Number(__ENV.RPS || 20);
const VUS = Number(__ENV.VUS || 20);
const DURATION = __ENV.DURATION || '30s';
const TIMEOUT = __ENV.TIMEOUT || '20s';
const GRACEFUL_STOP = __ENV.GRACEFUL_STOP || '30s';
const MAX_VUS = Number(__ENV.MAX_VUS || 300); // Per open-model scenario.
const PREALLOC_SECONDS = Number(__ENV.PREALLOC_SECONDS || 0.75);
const CLOSED_PACING = Number(__ENV.CLOSED_PACING || 0);
const SLO_P95_MS = Number(__ENV.SLO_P95_MS || 500);
const BASE_URL = (__ENV.BASE_URL || 'http://karina-plokhuta-load-api:8000').replace(/\/$/, '');
const STAGE = __ENV.STAGE || (MODE === 'open' ? `rps-${RPS}` : `vus-${VUS}`);
const SUMMARY_FILE = __ENV.SUMMARY_FILE || 'summary.json';
const FREE_SLOTS_FILE = __ENV.FREE_SLOTS_FILE || './free-slots.json';
const PERIOD = `start=${encodeURIComponent('2026-10-01T00:00:00Z')}&end=${encodeURIComponent('2027-02-04T00:00:00Z')}`;
const PROFILE = [
  ['slots', 0.35], ['list', 0.20], ['detail', 0.10], ['summary', 0.10],
  ['auth', 0.05], ['services', 0.05], ['specialists', 0.05], ['bookingpair', 0.05],
];
// 19 iterations produce 20 HTTP requests: bookingpair produces create + cancel.
const CLOSED_PATTERN = [
  'slots', 'slots', 'slots', 'slots', 'slots', 'slots', 'slots',
  'list', 'list', 'list', 'list', 'detail', 'detail', 'summary', 'summary',
  'auth', 'services', 'specialists', 'bookingpair',
];

function durationSeconds(value) {
  const units = { ms: 0.001, s: 1, m: 60, h: 3600 };
  const tokens = String(value).match(/(?:\d+(?:\.\d+)?)(?:ms|s|m|h)/g);
  if (!tokens || tokens.join('') !== String(value)) throw new Error(`Unsupported duration: ${value}`);
  return tokens.reduce((total, token) => {
    const match = token.match(/^(\d+(?:\.\d+)?)(ms|s|m|h)$/);
    return total + Number(match[1]) * units[match[2]];
  }, 0);
}

if (!['open', 'closed', 'warm'].includes(MODE)) throw new Error('MODE must be open or closed');
if (!Number.isInteger(RPS) || RPS < 1) throw new Error('RPS must be a positive integer');
if (!Number.isInteger(VUS) || VUS < 1) throw new Error('VUS must be a positive integer');
if (!Number.isInteger(MAX_VUS) || MAX_VUS < 1) throw new Error('MAX_VUS must be positive integer');
if (!Number.isFinite(PREALLOC_SECONDS) || PREALLOC_SECONDS <= 0) throw new Error('PREALLOC_SECONDS must be positive');
if (!Number.isFinite(CLOSED_PACING) || CLOSED_PACING < 0) throw new Error('CLOSED_PACING must be nonnegative');

const freeSlots = new SharedArray('unique free slots for this seeded stage', () => {
  const source = JSON.parse(open(FREE_SLOTS_FILE));
  const rows = Array.isArray(source) ? source : source.slots;
  if (!Array.isArray(rows) || rows.length === 0) throw new Error('Free-slot JSON must contain a nonempty array');
  const seen = new Set();
  return rows.map((row) => {
    const slot = typeof row === 'number' ? { slot_id: row, service_id: 1 } : {
      slot_id: row.slot_id === undefined ? row.id : row.slot_id,
      service_id: row.service_id === undefined ? 1 : row.service_id,
    };
    if (!Number.isInteger(slot.slot_id) || slot.slot_id < 1 ||
        !Number.isInteger(slot.service_id) || slot.service_id < 1 || seen.has(slot.slot_id)) {
      throw new Error('Free-slot IDs and service IDs must be positive integers; slot IDs must be unique');
    }
    seen.add(slot.slot_id);
    return slot;
  });
});
const minimumSlots = Math.ceil(RPS * 0.05 * durationSeconds(DURATION));
if (MODE === 'open' && freeSlots.length < minimumSlots) {
  throw new Error(`Need at least ${minimumSlots} free slots for this stage; received ${freeSlots.length}`);
}

const iterationsStarted = new Counter('load_iterations_started');
const requestsStarted = new Counter('load_requests_started');
const requestsFinished = new Counter('load_requests_finished');
const successes = new Counter('load_requests_successful');
const failures = new Rate('load_request_failure');
const inputErrors = new Counter('load_booking_input_errors');
const cancelSkipped = new Counter('load_cancel_skipped');
const wallMs = new Trend('load_http_wall_ms', true);
const serverMs = new Trend('load_server_ms', true);
const dbMs = new Trend('load_db_ms', true);
const appMs = new Trend('load_app_ms', true);
const connectMs = new Trend('load_connect_ms', true);
const transactionMs = new Trend('load_transaction_ms', true);
const queryCount = new Trend('load_query_count');

const scenarios = {};
if (MODE === 'open' || MODE === 'warm') {
  for (const [name, share] of PROFILE) {
    if (MODE === 'warm' && name === 'bookingpair') continue;
    scenarios[name] = {
      executor: 'constant-arrival-rate', exec: name, rate: Math.round(RPS * share * 20),
      timeUnit: '20s', duration: DURATION, gracefulStop: GRACEFUL_STOP,
      preAllocatedVUs: Math.min(MAX_VUS, Math.max(3, Math.ceil(RPS * share * PREALLOC_SECONDS) + 2)),
      maxVUs: MAX_VUS,
    };
  }
} else {
  scenarios.mixed_closed = {
    executor: 'constant-vus', exec: 'closed', vus: VUS, duration: DURATION,
    gracefulStop: GRACEFUL_STOP,
  };
}

const thresholds = {
  load_http_wall_ms: [`p(95)<${SLO_P95_MS}`],
  load_request_failure: ['rate<0.01'],
  load_booking_input_errors: ['count==0'],
  load_cancel_skipped: ['count==0'],
};
// These also create stable per-operation submetrics in the summary JSON.
for (const op of ['slots', 'list', 'detail', 'summary', 'auth', 'services', 'specialists', 'create', 'cancel']) {
  thresholds[`load_http_wall_ms{op:${op}}`] = [`p(95)<${SLO_P95_MS}`];
}
if (MODE === 'open') thresholds.dropped_iterations = ['count==0'];

export const options = {
  scenarios, thresholds, summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
  // Do not retain dynamic cancellation URLs as high-cardinality metric labels.
  systemTags: ['status', 'method', 'name', 'scenario', 'error', 'error_code', 'expected_response', 'check'],
  tags: { project: 'karina_plokhuta', stage: STAGE, load_mode: MODE, phase: __ENV.PHASE || 'measure' },
  discardResponseBodies: false, noConnectionReuse: false, noVUConnectionReuse: false,
};

function positiveInt(value) { return Number.isInteger(value) && value > 0; }
function isPage(body) {
  return body && Array.isArray(body.items) && Number.isInteger(body.total) && body.total >= body.items.length &&
    body.page === 1 && body.size === 20 && body.items.length <= 20;
}
function hasAppointment(body) {
  return body && positiveInt(body.id) && positiveInt(body.slot_id) && positiveInt(body.account_id) &&
    positiveInt(body.specialist_id) && positiveInt(body.service_id) &&
    typeof body.starts_at === 'string' && typeof body.ends_at === 'string' &&
    ['booked', 'cancelled'].includes(body.status);
}
function addHeader(metric, response, header, tags) {
  const raw = response.headers[header];
  if (raw !== undefined && raw !== '') {
    const value = Number(raw);
    if (Number.isFinite(value) && value >= 0) metric.add(value, tags);
  }
}

function request(op, method, path, body, expectedStatus, validate) {
  const tags = { op };
  const params = {
    timeout: TIMEOUT, tags: { op, name: op },
    headers: { Authorization: 'Basic ZGVtbzpkZW1v', 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
    responseCallback: http.expectedStatuses(expectedStatus),
  };
  requestsStarted.add(1, tags);
  const started = Date.now();
  const response = http.request(method, `${BASE_URL}${path}`, body === null ? null : JSON.stringify(body), params);
  wallMs.add(Date.now() - started, tags); // Includes blocked/connection time and receiving the entire body.
  requestsFinished.add(1, tags);
  let json = null;
  try { json = response.json(); } catch (_) { /* A non-JSON failure is still one failed HTTP request. */ }
  let valid = false;
  try { valid = Boolean(validate(json)); } catch (_) { valid = false; }
  const statusOK = response.status === expectedStatus;
  check(response, {
    [`${op}: expected HTTP status`]: () => statusOK,
    [`${op}: JSON contract`]: () => valid,
  }, tags);
  failures.add(!(statusOK && valid), tags);
  if (statusOK && valid) successes.add(1, tags);
  addHeader(serverMs, response, 'X-Server-Ms', tags);
  addHeader(dbMs, response, 'X-Db-Ms', tags);
  addHeader(appMs, response, 'X-App-Ms', tags);
  addHeader(connectMs, response, 'X-Connect-Ms', tags);
  addHeader(transactionMs, response, 'X-Transaction-Ms', tags);
  addHeader(queryCount, response, 'X-Query-Count', tags);
  return { response, json, ok: statusOK && valid };
}

const operations = {
  slots: () => request('slots', 'GET', `/api/slots?${PERIOD}&service_id=1&page=1&size=20`, null, 200,
    (b) => isPage(b) && b.items.every((x) => positiveInt(x.id) && positiveInt(x.specialist_id) &&
      typeof x.specialist === 'string' && typeof x.starts_at === 'string' && typeof x.ends_at === 'string')),
  list: () => request('list', 'GET', '/api/appointments?page=1&size=20&status=booked&specialist_id=1', null, 200,
    (b) => isPage(b) && b.items.every((x) => x.status === 'booked' && x.specialist_id === 1 &&
      positiveInt(x.id) && typeof x.service === 'string' && typeof x.specialist === 'string')),
  detail: () => request('detail', 'GET', '/api/appointments/1', null, 200,
    (b) => hasAppointment(b) && b.id === 1 && typeof b.service === 'string' &&
      typeof b.specialist === 'string' && Number.isFinite(b.duration_minutes) &&
      typeof b.slot_starts_at === 'string' && typeof b.slot_ends_at === 'string'),
  summary: () => request('summary', 'GET', `/api/summary?${PERIOD}`, null, 200,
    (b) => b && Number.isInteger(b.total) && b.total >= 50000 && Number.isInteger(b.cancelled) &&
      b.cancelled >= 0 && b.cancelled <= b.total && Number.isFinite(b.cancelled_percent) &&
      b.cancelled_percent >= 0 && b.cancelled_percent <= 100 && Array.isArray(b.items) &&
      b.items.length === 200 && b.items.every((x) => positiveInt(x.id) && Number.isFinite(x.utilization_percent))),
  auth: () => request('auth', 'GET', '/api/auth', null, 200, (b) => b && b.id === 1 && b.username === 'demo'),
  services: () => request('services', 'GET', '/api/services', null, 200,
    (b) => b && Array.isArray(b.items) && b.items.length === 30 && b.items.every((x) =>
      positiveInt(x.id) && typeof x.name === 'string' && positiveInt(x.duration_minutes))),
  specialists: () => request('specialists', 'GET', '/api/specialists?service_id=1', null, 200,
    (b) => b && Array.isArray(b.items) && b.items.length === 7 && b.items.every((x) =>
      positiveInt(x.id) && x.service_id === 1 && typeof x.name === 'string')),
};

function bookingPair(index) {
  if (index >= freeSlots.length) {
    inputErrors.add(1, { op: 'create' });
    check(false, { 'booking: enough unique prepared slots': (value) => value }, { op: 'create' });
    return;
  }
  const slot = freeSlots[index];
  const created = request('create', 'POST', '/api/appointments', slot, 201,
    (b) => hasAppointment(b) && b.slot_id === slot.slot_id && b.service_id === slot.service_id && b.status === 'booked');
  if (!created.json || !positiveInt(created.json.id) || created.response.status !== 201) {
    cancelSkipped.add(1, { op: 'cancel' });
    return;
  }
  const id = created.json.id;
  request('cancel', 'POST', `/api/appointments/${id}/cancel`, null, 200,
    (b) => hasAppointment(b) && b.id === id && b.status === 'cancelled' && typeof b.cancelled_at === 'string');
}

function startOperation(op) { iterationsStarted.add(1, { workload: op }); }
export function slots() { startOperation('slots'); operations.slots(); }
export function list() { startOperation('list'); operations.list(); }
export function detail() { startOperation('detail'); operations.detail(); }
export function summary() { startOperation('summary'); operations.summary(); }
export function auth() { startOperation('auth'); operations.auth(); }
export function services() { startOperation('services'); operations.services(); }
export function specialists() { startOperation('specialists'); operations.specialists(); }
export function bookingpair() { startOperation('bookingpair'); bookingPair(exec.scenario.iterationInTest); }
export function closed() {
  const index = exec.scenario.iterationInTest;
  const op = CLOSED_PATTERN[index % CLOSED_PATTERN.length];
  startOperation(op);
  if (op === 'bookingpair') bookingPair(Math.floor(index / CLOSED_PATTERN.length));
  else operations[op]();
  if (CLOSED_PACING > 0) sleep(CLOSED_PACING); // Never used in the open model.
}

export function handleSummary(data) {
  data.configuration = {
    project: 'karina_plokhuta', mode: MODE, rps: MODE === 'open' ? RPS : null,
    vus: MODE === 'closed' ? VUS : null, duration: DURATION, duration_seconds: durationSeconds(DURATION),
    graceful_stop: GRACEFUL_STOP, timeout: TIMEOUT, max_vus_per_scenario: MAX_VUS,
    closed_pacing_seconds: MODE === 'closed' ? CLOSED_PACING : null,
    base_url: BASE_URL, stage: STAGE, phase: __ENV.PHASE || 'measure',
    slo_p95_ms: SLO_P95_MS, error_limit: 0.01, free_slots: freeSlots.length,
    profile_http_percent: { slots: 35, list: 20, detail: 10, summary: 10, auth: 5,
      services: 5, specialists: 5, create: 5, cancel: 5 },
    note: 'Summary includes drain; calculate measurement-window throughput from --out json timestamps, not this aggregate.',
  };
  const keys = ['http_reqs', 'load_requests_started', 'load_requests_finished', 'load_requests_successful',
    'load_request_failure', 'load_http_wall_ms', 'dropped_iterations', 'load_booking_input_errors', 'load_cancel_skipped'];
  const lines = [`karina_plokhuta | ${MODE} | ${STAGE} | ${DURATION}`, 'Aggregate k6 summary (including graceful drain):'];
  for (const key of keys) if (data.metrics[key]) lines.push(`${key}: ${JSON.stringify(data.metrics[key].values)}`);
  for (const [key, metric] of Object.entries(data.metrics)) {
    if (key.startsWith('load_http_wall_ms{')) lines.push(`${key}: ${JSON.stringify(metric.values)}`);
  }
  return { [SUMMARY_FILE]: JSON.stringify(data, null, 2), stdout: `${lines.join('\n')}\n` };
}
