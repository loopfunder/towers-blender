// Spec 28B optional ephemeral visitor presence controller.
// Fails silently when offline or unavailable; validates and clamps every peer coordinate and handle.
import { PROJECT_SLUG } from './activity.js';

function sanitizePoint(raw) {
  if (!Number.isFinite(raw?.x) || !Number.isFinite(raw?.y)) return null;
  const clamp = (v) => Math.max(-70, Math.min(70, v));
  const pt = { x: clamp(raw.x), y: clamp(raw.y) };
  if (typeof raw.slot === 'string' && /^[a-z0-9-]{1,64}$/.test(raw.slot)) pt.slot = raw.slot;
  return pt;
}

export function createPresenceController({
  load = () => import('https://loopfunder.com/js/world-presence.js'),
  onChange,
  now = Date.now,
}) {
  let generation = 0;
  let channel = null;
  let lastMove = -Infinity;
  let prevPoint = null;
  let queue = Promise.resolve();

  function leave() {
    const prev = channel;
    channel = null;
    try {
      return Promise.resolve(prev?.leave()).catch(() => {});
    } catch {
      return Promise.resolve();
    }
  }

  return {
    enable(enabled) {
      const turn = ++generation;
      const closing = leave();
      lastMove = -Infinity;
      prevPoint = null;
      onChange([], 0);

      queue = queue.then(async () => {
        await closing;
        if (!enabled || turn !== generation) return false;
        try {
          const api = await load();
          if (turn !== generation) return false;
          const joined = await api.join(PROJECT_SLUG, {
            endpoint: 'https://loopfunder.com/api/desk',
            onChange(state) {
              if (turn !== generation) return;
              if (state?.enabled === false) {
                onChange([], 0);
                return;
              }
              const rows = Array.isArray(state) ? state : state?.visitors;
              if (!Array.isArray(rows)) return;
              const peers = [];
              for (const raw of rows.slice(0, 100)) {
                if (state.selfKey && raw?.key === state.selfKey) continue;
                const p = sanitizePoint(raw);
                if (p) {
                  const handle = typeof raw.handle === 'string' && /^[~@]?[a-z0-9][a-z0-9-]{0,38}$/i.test(raw.handle)
                    ? raw.handle
                    : 'a visitor';
                  peers.push({ ...p, handle });
                }
                if (peers.length === 50) break;
              }
              const count = Number.isSafeInteger(state.count) && state.count >= 0
                ? state.count
                : peers.length + 1;
              onChange(peers, count);
            },
          });
          if (joined === false || joined?.active === false) return false;
          channel = typeof joined?.move === 'function' ? joined : api;
          if (turn !== generation) {
            await leave();
            return false;
          }
          return true;
        } catch {
          return false;
        }
      });
      return queue;
    },
    move(raw) {
      const p = sanitizePoint(raw);
      const t = now();
      if (!channel || !p || t - lastMove < 200) return;
      if (prevPoint && p.x === prevPoint.x && p.y === prevPoint.y && p.slot === prevPoint.slot) return;
      lastMove = t;
      prevPoint = p;
      try {
        Promise.resolve(channel.move(p)).catch(() => {});
      } catch { /* ignore */ }
    },
  };
}
