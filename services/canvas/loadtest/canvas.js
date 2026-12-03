// canvas 부하 테스트 사용자(k6). run.py가 부른다. 방법과 결과는 docs/backend/canvas.md 15장.
// 사용자 한 명: WebSocket 접속 → 변경·커서·접속자 구독 → 커서를 움직이며 몇 초마다 카드를 옮겨 저장한다.
// 보낸 시각을 좌표(x)에 실어, 받는 쪽이 도착까지 걸린 시간을 잰다.
import { WebSocket } from 'k6/websockets';
import http from 'k6/http';
import crypto from 'k6/crypto';
import encoding from 'k6/encoding';
import { Counter, Trend } from 'k6/metrics';

const BASES = __ENV.BASES.split(',');
const USERS = Number(__ENV.USERS);
const PER_CANVAS = Number(__ENV.PER_CANVAS);
const CURSOR_HZ = Number(__ENV.CURSOR_HZ);
const SAVE_SECONDS = Number(__ENV.SAVE_SECONDS);
const RAMP_MS = Number(__ENV.RAMP) * 1000;
const HOLD_MS = Number(__ENV.HOLD) * 1000;

const seen = new Trend('edit_seen_ms');        // 저장 요청을 보낸 때 → 다른 사람에게 도착
const cursorSeen = new Trend('cursor_seen_ms');
const saved = new Trend('save_ms');
const saveFailed = new Counter('save_failed');
const received = new Counter('messages_received');
const dropped = new Counter('ws_dropped');     // 테스트가 끝나기 전에 끊긴 연결
const refused = new Counter('ws_refused');     // STOMP 연결·구독 거절

export const options = {
  scenarios: { users: { executor: 'per-vu-iterations', vus: USERS, iterations: 1, maxDuration: '15m' } },
  setupTimeout: '5m',
  summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max', 'count'],
};

const userId = (n) => 1000 + n;                // n은 0부터
const uuid = () => {
  const h = crypto.md5(`${Math.random()}${Date.now()}${__VU}`, 'hex');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-4${h.slice(13, 16)}-a${h.slice(17, 20)}-${h.slice(20)}`;
};

function token(id) {
  const enc = (o) => encoding.b64encode(JSON.stringify(o), 'rawurl');
  const now = Math.floor(Date.now() / 1000);
  const body = `${enc({ alg: 'HS256' })}.${enc({ sub: String(id), role: 'USER', iat: now, exp: now + 3600 })}`;
  return `${body}.${crypto.hmac('sha256', __ENV.JWT_SECRET, body, 'base64rawurl')}`;
}

const headers = (id) => ({ headers: { Authorization: `Bearer ${token(id)}`, 'Content-Type': 'application/json' } });

// 캔버스마다 첫 사용자가 소유자, 나머지는 편집자. 사용자마다 카드 하나를 맡는다(같은 카드를 다투지 않게)
export function setup() {
  const canvases = [];
  for (let first = 0; first < USERS; first += PER_CANVAS) {
    const members = [];
    for (let n = first; n < Math.min(first + PER_CANVAS, USERS); n++) members.push(n);
    const res = http.post(`${BASES[0]}/api/v1/canvases`, JSON.stringify({
      name: '부하 테스트', quarter: '2026년 1분기', editorIds: members.slice(1).map(userId),
    }), headers(userId(first)));
    if (res.status >= 300) throw new Error(`캔버스를 만들지 못함: ${res.status} ${res.body}`);
    const id = res.json('data.id');
    const cards = members.map(() => uuid());
    const add = http.post(`${BASES[0]}/api/v1/canvases/${id}/events`, JSON.stringify({
      requestId: uuid(),
      events: cards.map((cardId) => ({ type: 'add_card', cardId, tableId: 'SKT_2026Q1_is', rows: [1], cols: [0] })),
    }), headers(userId(first)));
    if (add.status >= 300) throw new Error(`카드를 만들지 못함: ${add.status} ${add.body}`);
    canvases.push({ id, cards });
  }
  return { canvases, measureFrom: Date.now() + RAMP_MS + 3000, endAt: Date.now() + RAMP_MS + 3000 + HOLD_MS };
}

export default function (data) {
  const n = __VU - 1;
  const me = userId(n);
  const canvas = data.canvases[Math.floor(n / PER_CANVAS)];
  const cardId = canvas.cards[n % PER_CANVAS];
  const base = BASES[n % BASES.length];
  const auth = headers(me);
  const measuring = () => Date.now() >= data.measureFrom && Date.now() < data.endAt;

  setTimeout(() => {
    const ws = new WebSocket(`${base.replace('http', 'ws')}/api/v1/ws`);
    const timers = [];
    let closing = false;
    let cursors = 0;
    const every = (ms, f) => timers.push(setInterval(f, ms));
    const topic = (name) => `/topic/canvases/${canvas.id}/${name}`;

    ws.onopen = () => ws.send(`CONNECT\naccept-version:1.2\nheart-beat:0,0\n${'Authorization:' + auth.headers.Authorization}\n\n\0`);
    ws.onmessage = ({ data: frame }) => {
      if (frame.startsWith('MESSAGE')) {
        const measure = measuring();
        if (measure) received.add(1);
        const isEvent = frame.includes(`destination:${topic('events')}\n`);
        if (measure && isEvent) {
          const body = JSON.parse(frame.slice(frame.indexOf('\n\n') + 2, -1));
          if (body.author.id !== me) body.events.forEach((e) => seen.add(Date.now() - e.x));
        } else if (measure && frame.includes('/cursors\n') && cursors++ % 20 === 0) {  // 커서는 많아서 스무 번에 한 번만 잰다
          const x = /"x":([0-9.E+]+)/.exec(frame);
          if (x) cursorSeen.add(Date.now() - Number(x[1]));
        }
      } else if (frame.startsWith('CONNECTED')) {
        ['events', 'cursors', 'presence'].forEach((name) => ws.send(`SUBSCRIBE\nid:${name}\ndestination:${topic(name)}\n\n\0`));
        if (CURSOR_HZ > 0) {
          every(1000 / CURSOR_HZ, () => ws.send(
            `SEND\ndestination:/app/canvases/${canvas.id}/cursor\ncontent-type:application/json\n\n{"x":${Date.now()},"y":1}\0`));
        }
        timers.push(setTimeout(() => {
          const save = () => {
            const sentAt = Date.now();
            http.asyncRequest('POST', `${base}/api/v1/canvases/${canvas.id}/events`, JSON.stringify({
              requestId: uuid(), events: [{ type: 'move_card', cardId, x: sentAt, y: 1 }],
            }), auth).then((res) => {
              if (!measuring()) return;
              if (res.status === 200) saved.add(res.timings.duration); else saveFailed.add(1);
            });
          };
          save();
          every(SAVE_SECONDS * 1000, save);
        }, Math.random() * SAVE_SECONDS * 1000));
      } else if (frame.startsWith('ERROR')) {
        refused.add(1);
      }
    };
    ws.onclose = () => {
      if (!closing) dropped.add(1);
      timers.forEach((t) => { clearInterval(t); clearTimeout(t); });
    };
    setTimeout(() => { closing = true; timers.forEach((t) => { clearInterval(t); clearTimeout(t); }); ws.close(); },
      Math.max(0, data.endAt - Date.now()));
  }, (n / USERS) * RAMP_MS);
}

export function handleSummary(data) {
  return { [__ENV.OUT]: JSON.stringify(data.metrics) };
}
