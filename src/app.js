// Application controller for City of Towers in Blender.
// Zero innerHTML usage: all text rendered via textContent.
import {
  CATALOG_URL,
  createCityViewer,
  mergeCatalogIntoIndex,
  pieceUrl,
} from './shared-viewer.js';
import { claimUrl, relativeTime, slotLabel, watchActivity } from './activity.js';
import { createPresenceController } from './presence.js';
import { makeReplay, replayFrame } from './replay.js';

const stageEl = document.getElementById('stage');
const inspectorEl = document.getElementById('inspector');
const listEl = document.getElementById('plot-list');
const creditsEl = document.getElementById('credits-list');
const boxCreditsEl = document.getElementById('box-credits-list');
const statsEl = document.getElementById('city-stats');
const tierFilterEl = document.getElementById('tier-filter');
const skyBtn = document.getElementById('sky-toggle');
const avenueWalkBtn = document.getElementById('avenue-walk');
const liveToggle = document.getElementById('live-toggle');
const liveStatusEl = document.getElementById('live-status');
const presenceToggle = document.getElementById('presence-toggle');
const replayBarEl = document.getElementById('replay-bar');
const replayRangeEl = document.getElementById('replay-range');
const replayPlayBtn = document.getElementById('replay-play');
const replayCaptionEl = document.getElementById('replay-caption');

let indexData = null;
let liveMap = new Map();
let duskMode = false;
let replayData = null;
let replayPlaying = false;
let replayTimer = null;

function contributorHref(handle, projectSlug = 'towers-blender') {
  const h = String(handle || '').trim();
  if (h.startsWith('@') && h.length > 1) return `https://github.com/${encodeURIComponent(h.slice(1))}`;
  if (h) return `https://loopfunder.com/help-build/${projectSlug}/by/${encodeURIComponent(h)}`;
  return `https://loopfunder.com/help-build/${projectSlug}`;
}

function makeLink(href, text, className = '', external = true) {
  const a = document.createElement('a');
  if (className) a.className = className;
  a.href = href;
  a.textContent = text;
  if (external) {
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
  }
  return a;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const viewer = createCityViewer({
  container: stageEl,
  onSelect: (id) => selectPlot(id, { push: true }),
  onWalkState: (active) => {
    if (!avenueWalkBtn) return;
    avenueWalkBtn.classList?.toggle?.('is-active', active);
    avenueWalkBtn.textContent = active ? 'Stop walk' : 'Avenue walk';
  },
});

function framePlot(item) {
  if (item.built && replayData) {
    // Choosing a tower which has not appeared yet should never frame an empty lot.
    const step = Number(replayRangeEl.value);
    if (!replayFrame(replayData, step).ids.has(item.id)) {
      const next = replayData.events.findIndex((event, i) => i >= step && event.id === item.id && !event.remove);
      if (next >= 0) {
        pauseReplay();
        replayRangeEl.value = String(next + 1);
        applyReplayStep(next + 1);
      }
    }
  }
  viewer.focusPlot(item.id, item.geometry?.height_m ?? (item.height_band?.min_m + item.height_band?.max_m) * 0.5);
  const rect = stageEl.getBoundingClientRect?.();
  if (rect && (rect.top < 0 || rect.bottom > window.innerHeight)) {
    stageEl.scrollIntoView({
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
      block: 'center',
    });
  }
}

function selectPlot(id, { frame = false, push = false } = {}) {
  const item = indexData?.items.find((it) => it.id === id);
  if (!item) return false;
  const hash = `#${id}`;
  if (push && window.location.hash !== hash) window.history.pushState(null, '', hash);
  viewer.selectItem(id);
  if (frame) framePlot(item);
  renderInspector(item);
  return true;
}

function selectDefaultPlot() {
  const first = indexData.items.find((item) => item.built) ?? indexData.items[0];
  if (first) selectPlot(first.id);
}

function restorePlotFromHash() {
  return selectPlot(window.location.hash.slice(1), { frame: true });
}

window.addEventListener('hashchange', () => {
  if (!indexData) return;
  if (window.location.hash) {
    restorePlotFromHash();
  } else {
    viewer.focusPreset('skyline');
    selectDefaultPlot();
  }
});

function renderInspector(item) {
  inspectorEl.replaceChildren();
  const title = item.part?.title ?? item.title;

  const head = el('div', 'insp-head');
  head.append(
    el('span', 'insp-id', `${item.id.toUpperCase()} · ROW ${item.grid.row + 1} COL ${item.grid.col + 1}`),
    el('span', `badge badge-${item.tier}`, item.tier),
  );
  inspectorEl.appendChild(head);
  inspectorEl.appendChild(el('h3', 'insp-title', title));

  if (item.preview) {
    const img = document.createElement('img');
    img.className = 'insp-preview';
    img.src = item.preview;
    img.alt = `${title} preview`;
    inspectorEl.appendChild(img);
  }

  inspectorEl.appendChild(el('p', 'insp-summary', item.part?.note ?? item.detail.summary));

  const meta = el('dl', 'insp-meta');
  const addRow = (k, v) => {
    meta.append(el('dt', '', k), el('dd', '', v));
  };
  addRow('Height band', `${item.height_band.min_m} to ${item.height_band.max_m} m`);
  addRow('Effort', `${item.detail.effort.model} effort (~${item.detail.effort.minutes} min)`);
  if (item.built && item.geometry) {
    const maker = item.builder || '~towers-seed';
    const makerDd = el('dd', '');
    makerDd.appendChild(makeLink(contributorHref(maker, 'towers-blender'), maker, 'credit-link'));
    meta.append(el('dt', '', 'Maker'), makerDd);
    addRow('Height', `${item.geometry.height_m} m`);
    addRow('Geometry', `${item.geometry.triangles.toLocaleString()} tris · ${item.geometry.materials} PBR mats`);
    addRow('Off-axis surface', `${(item.geometry.off_axis_area_share * 100).toFixed(1)}% · ${item.geometry.distinct_normals} normals`);
    addRow('Bundle size', `${(item.part.total_bytes / 1024).toFixed(1)} KB (${item.part.licence})`);
  } else if (item.built) {
    const maker = item.builder || '~towers-seed';
    const makerDd = el('dd', '');
    makerDd.appendChild(makeLink(contributorHref(maker, 'towers-blender'), maker, 'credit-link'));
    meta.append(el('dt', '', 'Maker'), makerDd);
  } else {
    const liveRow = liveMap.get(item.id);
    if (liveRow) addRow('Desk status', slotLabel(liveRow));
    addRow('Footprint', '29 × 29 m inside 30 × 30 m lot');
  }
  inspectorEl.appendChild(meta);

  const actions = el('div', 'insp-actions');
  const focusBtn = el('button', 'btn btn-secondary', item.built ? 'Frame tower' : 'Frame plot');
  focusBtn.type = 'button';
  focusBtn.addEventListener('click', () => framePlot(item));
  actions.appendChild(focusBtn);

  if (item.built) {
    actions.appendChild(makeLink(item.pieceUrl || pieceUrl(item.id), 'Piece page', 'btn btn-primary'));
  } else {
    const claim = document.createElement('a');
    claim.className = 'btn btn-primary';
    claim.href = claimUrl(item.id);
    claim.target = '_blank';
    claim.rel = 'noopener noreferrer';
    claim.textContent = 'Claim plot ticket';
    actions.appendChild(claim);
  }
  inspectorEl.appendChild(actions);

  const needsHead = el('h4', 'insp-sub', 'Ticket requirements');
  const ul = el('ul', 'insp-needs');
  for (const n of item.detail.needs) {
    ul.appendChild(el('li', '', n));
  }
  inspectorEl.append(needsHead, ul);
}

function renderList() {
  if (!indexData) return;
  const filter = tierFilterEl.value;
  listEl.replaceChildren();
  for (const item of indexData.items) {
    if (filter === 'built' && !item.built) continue;
    if (filter === 'open' && item.built) continue;
    if (['starter', 'standard', 'showcase'].includes(filter) && item.tier !== filter) continue;

    const card = el('button', `plot-card ${item.built ? 'is-built' : 'is-open'}`);
    card.type = 'button';
    const top = el('div', 'card-top');
    top.append(
      el('span', 'card-id', item.id.toUpperCase()),
      el('span', `badge badge-${item.tier}`, item.tier),
    );
    card.appendChild(top);
    card.appendChild(el('div', 'card-title', item.part?.title ?? item.title));
    const subText = item.built
      ? `${item.builder} · ${item.geometry?.height_m ?? 0} m · ${(item.geometry?.triangles ?? 0).toLocaleString()} tris`
      : `${item.detail.effort.model} effort · ${item.height_band.min_m}–${item.height_band.max_m} m`;
    card.appendChild(el('div', 'card-sub', subText));
    const liveRow = liveMap.get(item.id);
    if (!item.built && liveRow) {
      card.appendChild(el('div', 'card-live', slotLabel(liveRow)));
    }
    card.addEventListener('click', () => {
      selectPlot(item.id, { frame: true, push: true });
    });
    listEl.appendChild(card);
  }
}

function renderCredits() {
  creditsEl.replaceChildren();
  for (const entry of indexData.credits ?? []) {
    const li = el('li', 'credit-row');
    const strong = el('strong', '');
    strong.appendChild(makeLink(contributorHref(entry.handle, 'towers-blender'), entry.handle, 'credit-link'));
    li.append(strong, el('span', '', ' — '));
    (entry.towers ?? []).forEach((t, idx) => {
      if (idx > 0) li.appendChild(el('span', '', ', '));
      const a = makeLink(pieceUrl(t.id), `${t.id.toUpperCase()} ${t.title}`, 'credit-piece-link');
      li.appendChild(a);
    });
    creditsEl.appendChild(li);
  }

  boxCreditsEl.replaceChildren();
  for (const entry of indexData.box_city_credits ?? []) {
    const li = el('li', 'credit-row');
    const strong = el('strong', '');
    strong.appendChild(makeLink(contributorHref(entry.handle, 'city-of-towers'), entry.handle, 'credit-link'));
    li.append(strong, el('span', '', ` — ${entry.role} (`));
    (entry.plots ?? []).forEach((pid, idx) => {
      if (idx > 0) li.appendChild(el('span', '', ', '));
      li.appendChild(makeLink(`https://towers.loopfunder.com/#${encodeURIComponent(pid)}`, pid, 'credit-piece-link'));
    });
    li.appendChild(el('span', '', ')'));
    boxCreditsEl.appendChild(li);
  }
}

function applyReplayStep(step) {
  if (!replayData) return;
  const frame = replayFrame(replayData, step);
  viewer.setVisibleIds(frame.end ? null : frame.ids);
  replayCaptionEl.textContent = frame.event
    ? `${step} / ${replayData.events.length} · ${frame.event.id.toUpperCase()} ${frame.event.title}`
    : `0 / ${replayData.events.length} · Empty city grid`;
}

function pauseReplay() {
  replayPlaying = false;
  clearInterval(replayTimer);
  replayPlayBtn.textContent = 'Play build';
}

function setupReplay() {
  replayData = makeReplay(indexData.items);
  if (!replayData.events.length) return;
  replayBarEl.hidden = false;
  replayRangeEl.max = String(replayData.events.length);
  replayRangeEl.value = String(replayData.events.length);
  applyReplayStep(replayData.events.length);

  replayRangeEl.addEventListener('input', () => {
    pauseReplay();
    applyReplayStep(Number(replayRangeEl.value));
  });

  replayPlayBtn.addEventListener('click', () => {
    if (replayPlaying) {
      pauseReplay();
      return;
    }
    replayPlaying = true;
    replayPlayBtn.textContent = 'Pause';
    let cur = 0;
    replayRangeEl.value = '0';
    applyReplayStep(0);
    replayTimer = setInterval(() => {
      cur += 1;
      if (cur > replayData.events.length) {
        pauseReplay();
        return;
      }
      replayRangeEl.value = String(cur);
      applyReplayStep(cur);
    }, 850);
  });
}

// Controls
for (const btn of document.querySelectorAll('[data-preset]')) {
  btn.addEventListener('click', () => viewer.focusPreset(btn.dataset.preset));
}
if (avenueWalkBtn) {
  avenueWalkBtn.addEventListener('click', () => viewer.toggleAvenueWalk());
}
if (skyBtn) {
  skyBtn.addEventListener('click', () => {
    duskMode = !duskMode;
    skyBtn.textContent = duskMode ? 'Day sky' : 'Dusk sky';
    viewer.setLighting(duskMode);
  });
}
tierFilterEl.addEventListener('change', renderList);

const activity = watchActivity({
  onUpdate(state) {
    liveMap = state.live;
    viewer.setLiveConstruction?.(liveMap);
    const latest = state.recent[0];
    liveStatusEl.textContent = latest
      ? `Live · ${latest.item_id.toUpperCase()} ${latest.kind} (${relativeTime(latest.at)})`
      : 'Live · connected to desk';
    renderList();
  },
  onOffline() {
    liveStatusEl.textContent = 'Live feed unavailable offline';
  },
});
liveToggle.addEventListener('change', () => {
  activity.setLive(liveToggle.checked);
  if (!liveToggle.checked) liveStatusEl.textContent = 'Live activity off';
});
// A page that is left (or parked in the back/forward cache) stops polling the desk; one that
// comes back resumes if the visitor still has the live feed on.
window.addEventListener('pagehide', () => activity.setLive(false));
window.addEventListener('pageshow', (e) => {
  if (e.persisted && liveToggle.checked) activity.setLive(true);
});

const presence = createPresenceController({
  onChange(_peers, count) {
    liveStatusEl.textContent = count > 0 ? `${count} exploring now` : 'Presence active';
  },
});
presenceToggle.addEventListener('change', () => presence.enable(presenceToggle.checked));

async function fetchLiveCatalog() {
  try {
    const res = await fetch(CATALOG_URL, { credentials: 'omit' });
    if (!res || res.ok === false) return null;
    const doc = await res.json();
    return Array.isArray(doc?.pieces) ? doc : null;
  } catch {
    return null;
  }
}

async function init() {
  const [indexRes, liveCatalog] = await Promise.all([
    fetch('./parts/index.json'),
    fetchLiveCatalog(),
  ]);
  const rawIndex = await indexRes.json();
  indexData = mergeCatalogIntoIndex(rawIndex, liveCatalog);

  const totalSlots = indexData.counts?.total ?? indexData.items.length;
  const builtCount = indexData.liveBuiltCount ?? indexData.counts?.built ?? 0;
  const openCount = Math.max(0, totalSlots - builtCount);
  const cityTotal = indexData.counts?.city_plots_total ?? 120;
  statsEl.textContent = `${builtCount} built · ${openCount} open of the first ${totalSlots} plots · ${cityTotal} total city plots`;

  renderList();
  renderCredits();
  setupReplay();
  if (!restorePlotFromHash()) selectDefaultPlot();
  await viewer.loadIndex(indexData, liveCatalog);
  liveToggle.checked = true;
  activity.setLive(true);
}

init().catch((err) => {
  statsEl.textContent = `Could not load city index: ${err.message}`;
});
