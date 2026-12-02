// Spec 27B & 28B activity state machine and claim URL builder for City of Towers in Blender.
export const PROJECT_SLUG = 'towers-blender';
const BOARD_BASE = `https://loopfunder.com/help-build/${PROJECT_SLUG}`;
const LIVE_STATES = new Set(['claimed', 'submitted', 'checked', 'agreeing']);

export function claimUrl(itemId) {
  return `${BOARD_BASE}?claim=${encodeURIComponent(itemId)}`;
}

export function deskUrl(action) {
  return new URL(`https://loopfunder.com/api/desk?${new URLSearchParams({ action, project: PROJECT_SLUG })}`);
}

export function validHandle(value) {
  return typeof value === 'string' && /^[~@][a-z0-9][a-z0-9-]{0,38}$/i.test(value) ? value : '';
}

export function slotLabel(row) {
  if (!row) return '';
  const handle = validHandle(row.handle);
  if (row.state === 'accepted') return 'Accepted · awaiting published asset';
  if (row.state === 'claimed') return handle ? `Claimed by ${handle}` : 'Claimed';
  return handle ? `Being checked · ${handle}` : 'Being checked';
}

export function activityState(previous, page) {
  if (typeof page?.cursor !== 'string' || !Array.isArray(page.live) || !Array.isArray(page.events)) {
    throw new Error('Invalid activity payload');
  }
  const live = new Map();
  const accepted = new Map(previous?.accepted);
  const recent = [...(previous?.recent ?? [])];

  for (const row of page.live) {
    if (typeof row?.item_id === 'string' && LIVE_STATES.has(row.state)) {
      live.set(row.item_id, row);
    }
  }
  let seq = previous?.seq ?? -1;
  for (const e of page.events) {
    if (!Number.isSafeInteger(e?.seq) || e.seq <= seq || typeof e.item_id !== 'string') continue;
    seq = e.seq;
    recent.unshift(e);
    if (e.kind === 'accepted') accepted.set(e.item_id, e);
    if (e.kind === 'removed') accepted.delete(e.item_id);
  }
  return { live, accepted, recent: recent.slice(0, 20), seq, cursor: page.cursor };
}

export function watchActivity({ onUpdate, onOffline, get = fetch, schedule = setTimeout, cancel = clearTimeout }) {
  let enabled = false;
  let timer = null;
  let request = null;
  let state = null;
  let delay = 15_000;

  async function poll() {
    const current = new AbortController();
    request = current;
    try {
      const url = deskUrl('activity');
      if (state?.cursor) url.searchParams.set('since', state.cursor);
      const res = await get(url, {
        credentials: 'omit',
        signal: AbortSignal.any([current.signal, AbortSignal.timeout(8_000)]),
      });
      if (!res.ok) throw new Error('Activity unavailable');
      const page = await res.json();
      if (current.signal.aborted) return;
      state = activityState(state, page);
      delay = 15_000;
      onUpdate(state);
    } catch {
      if (current.signal.aborted) return;
      delay = Math.min(120_000, delay * 2);
      onOffline();
    } finally {
      if (request === current && enabled) timer = schedule(poll, delay);
    }
  }

  return {
    setLive(next) {
      if (next === enabled) return;
      enabled = next;
      if (enabled) {
        delay = 15_000;
        void poll();
      } else {
        cancel(timer);
        request?.abort();
        request = null;
      }
    },
  };
}

export function relativeTime(iso, now = Date.now()) {
  const age = Math.max(0, (now - Date.parse(iso)) / 1000);
  if (!Number.isFinite(age)) return 'Time unrecorded';
  if (age < 60) return 'Just now';
  if (age < 3600) return `${Math.floor(age / 60)}m ago`;
  if (age < 86400) return `${Math.floor(age / 3600)}h ago`;
  return `${Math.floor(age / 86400)}d ago`;
}
