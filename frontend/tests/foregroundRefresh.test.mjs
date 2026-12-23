import { test } from 'node:test';
import assert from 'node:assert/strict';
import { installForegroundRefresh } from '../src/services/foregroundRefresh.mjs';
function fixture(hidden = false) {
  const doc = new EventTarget();
  const win = new EventTarget();
  let time = 0, focused = !hidden;
  doc.hidden = hidden;
  doc.hasFocus = () => focused;
  const requests = [];
  const cleanup = installForegroundRefresh(doc, win, signal => {
    requests.push(signal);
    return new Promise(resolve => signal.addEventListener('abort', resolve, { once: true }));
  }, { now: () => time, idleMs: 100 });
  const emit = (target, type) => target.dispatchEvent(new Event(type));
  return { requests, cleanup, idle: () => { time += 200; },
    blur: () => { focused = false; emit(win, 'blur'); },
    focus: () => { focused = true; emit(win, 'focus'); },
    hide: () => { doc.hidden = true; emit(doc, 'visibilitychange'); },
    show: () => { doc.hidden = false; emit(doc, 'visibilitychange'); },
    input: () => emit(win, 'pointerdown') };
}
const flush = async () => { for (let i=0; i<8; i++) await Promise.resolve(); };
test('no initial, ongoing, hidden or unfocused requests; one return refresh', async () => {
  const f = fixture();
  f.input(); f.blur(); f.idle(); f.input(); f.hide(); f.focus(); f.input();
  await flush(); assert.equal(f.requests.length, 0);
  f.show(); f.focus(); f.input();
  await flush(); assert.equal(f.requests.length, 1);
  f.hide(); assert.equal(f.requests[0].aborted, true);
  f.show(); f.focus(); await flush(); assert.equal(f.requests.length, 2);
  f.cleanup(); assert.equal(f.requests[1].aborted, true);
});
test('idle causes no work until genuine return activity, then one refresh', async () => {
  const f = fixture();
  f.idle(); await flush(); assert.equal(f.requests.length, 0);
  f.input(); f.input(); await flush(); assert.equal(f.requests.length, 1);
  f.cleanup(); f.input(); f.blur(); f.focus(); await flush();
  assert.equal(f.requests.length, 1);
});
test('initially hidden, quick re-hide before dispatch, then resume', async () => {
  const f = fixture(true);
  f.show(); await flush(); assert.equal(f.requests.length, 0);
  f.focus(); f.hide(); await flush(); assert.equal(f.requests.length, 0);
  f.show(); await flush(); assert.equal(f.requests.length, 1);
  f.cleanup();
});
