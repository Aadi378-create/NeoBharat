// No polling or subscription. Resync once on return from an inactive period.
export function installForegroundRefresh(doc, win, refresh, { idleMs = 300000, now = Date.now } = {}) {
  let active = !doc.hidden && doc.hasFocus();
  let lastActivity = now();
  let pending = null;
  let disposed = false;
  const stop = () => {
    active = false;
    pending?.abort();
    pending = null;
  };
  const update = () => {
    if (disposed) return;
    if (doc.hidden || !doc.hasFocus()) {
      stop();
      return;
    }
    const returned = !active || now() - lastActivity >= idleMs;
    active = true;
    lastActivity = now();
    if (!returned || pending) return;
    const controller = new AbortController();
    pending = controller;
    Promise.resolve().then(() => {
      if (!controller.signal.aborted) return refresh(controller.signal);
    }).catch(() => {
      // Keep the last snapshot; explicit actions may still retry.
    }).finally(() => {
      if (pending === controller) pending = null;
    });
  };
  const activityEvents = ['pointerdown', 'keydown', 'touchstart', 'scroll', 'pointermove'];
  doc.addEventListener('visibilitychange', update);
  win.addEventListener('blur', stop);
  win.addEventListener('focus', update);
  for (const event of activityEvents) win.addEventListener(event, update, { passive: true });
  return () => {
    disposed = true;
    stop();
    doc.removeEventListener('visibilitychange', update);
    win.removeEventListener('blur', stop);
    win.removeEventListener('focus', update);
    for (const event of activityEvents) win.removeEventListener(event, update);
  };
}
