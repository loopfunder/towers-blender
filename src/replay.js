// Spec 27B deterministic chronological replay engine for Orchard Street Asset Study.
import { deskUrl, PROJECT_SLUG } from './activity.js';

export async function readTimeline(get = fetch) {
  try {
    const res = await get(deskUrl('timeline'), {
      credentials: 'omit',
      signal: AbortSignal.timeout(6_000),
    });
    if (!res.ok) return null;
    const data = await res.json();
    return data.project === PROJECT_SLUG && Array.isArray(data.items) ? data : null;
  } catch {
    return null;
  }
}

export function makeReplay(items, history) {
  const byId = new Map(items.map((item) => [item.item_id, item]));
  const built = new Set(items.filter((item) => item.built).map((item) => item.item_id));
  const events = [];
  const covered = new Set();

  function push(id, at, remove, handle, installation, title, historical = false) {
    events.push({ id, title, historical, at, remove, handle, installation, time: Date.parse(at) });
  }

  for (const [idx, row] of (history ?? []).entries()) {
    if (typeof row?.item_id !== 'string' || !Number.isFinite(Date.parse(row.accepted_at))) continue;
    const removed = Number.isFinite(Date.parse(row.removed_at));
    const item = byId.get(row.item_id);
    const installed = !removed && item?.built && item.builder && item.builder === row.handle;
    const title = installed ? (item.part?.title ?? row.title) : row.title;
    push(row.item_id, row.accepted_at, false, row.handle, idx, title, removed);
    if (removed) push(row.item_id, row.removed_at, true, row.handle, idx, row.title, true);
    else covered.add(row.item_id);
  }

  for (const id of built) {
    if (!covered.has(id)) {
      const item = byId.get(id);
      push(id, item.arrivedAt, false, item.builder, 'published', item.part?.title ?? item.title, false);
    }
  }

  events.sort(
    (a, b) =>
      (Number.isFinite(a.time) ? a.time : Infinity) - (Number.isFinite(b.time) ? b.time : Infinity) ||
      a.id.localeCompare(b.id) ||
      Number(a.installation) - Number(b.installation) ||
      Number(a.remove) - Number(b.remove),
  );

  return { events, built, duration: Math.min(40_000, Math.max(1_000, events.length * 450)) };
}

export function replayFrame(replay, step) {
  const clamped = Math.max(0, Math.min(step, replay.events.length));
  const active = new Map();
  for (let i = 0; i < clamped; i++) {
    const e = replay.events[i];
    if (!e.remove) active.set(e.id, e);
    else if (active.get(e.id)?.installation === e.installation) active.delete(e.id);
  }
  const end = clamped === replay.events.length;
  const historical = end
    ? new Set()
    : new Set([...active.values()].filter((e) => e.historical).map((e) => e.id));
  return {
    historical,
    ids: end ? new Set(replay.built) : new Set(active.keys()),
    end,
    event: replay.events[clamped - 1] ?? null,
  };
}
