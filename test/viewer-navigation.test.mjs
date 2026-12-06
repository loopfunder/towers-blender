import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { register } from 'node:module';
import { setImmediate } from 'node:timers/promises';
import { afterEach, it } from 'node:test';
import { makeReplay, replayFrame } from '../src/replay.js';

const catalogue = JSON.parse(readFileSync(new URL('../parts/index.json', import.meta.url), 'utf8'));
const baseP1 = catalogue.items.find(item => item.id === 'p001');
const baseP2 = catalogue.items.find(item => item.id === 'p002');
const syntheticPart = { title: 'Seed Fixture Tower', note: 'Fixture', licence: 'CC0-1.0', tool: 'Blender', tool_version: '4.2', bundle_sha256: 'a'.repeat(64) };
const syntheticGeom = { triangles: 4000, materials: 4, parts: 6, height_m: 32, footprint_m: [18, 18] };
const seed = { ...baseP1, built: true, builder: '~seed', arrivedAt: '2026-12-01T00:00:00Z', part: baseP1.part || syntheticPart, geometry: baseP1.geometry || syntheticGeom };
const seed2 = { ...baseP2, built: true, builder: '~seed', arrivedAt: '2026-12-01T01:00:00Z', part: baseP2.part || syntheticPart, geometry: baseP2.geometry || syntheticGeom };
const slot = catalogue.items.find(item => item.id === 'p018');
const archive = { ...slot, built: true, builder: '~sol-builder', arrivedAt: null,
  part: { ...seed.part, title: 'The Braided Archive' }, geometry: seed.geometry };
const vacancy = { ...slot, id: 'p019', item_id: 'p019', built: false, builder: null, part: null };
const index = { ...catalogue, items: [seed, seed2, archive, vacancy] };
const app = new URL('../src/app.js', import.meta.url);
const viewerModule = 'data:text/javascript,' + encodeURIComponent(`
  export const CATALOG_URL = 'https://loopfunder.com/catalog/towers-blender.json';
  export const pieceUrl = (id) => 'https://loopfunder.com/help-build/towers-blender/piece/' + encodeURIComponent(id);
  export const mergeCatalogIntoIndex = (idx) => idx;
  export const createCityViewer = (options) => globalThis.testCityViewer(options);
`);
const hook = 'data:text/javascript,' + encodeURIComponent(`
  export function resolve(specifier, context, nextResolve) {
    if (specifier === './shared-viewer.js' && context.parentURL.startsWith(${JSON.stringify(app.href + '?')})) {
      return { url: ${JSON.stringify(viewerModule)}, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  }
`);
register(hook);

class Element extends EventTarget {
  children = [];
  value = '';
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.append(node); }
  replaceChildren() { this.children = []; }
  click() { this.dispatchEvent(new Event('click')); }
}

let run = 0;
const openPages = [];
// Each test loads a fresh copy of the page; leave it afterwards the way a browser tab would.
afterEach(() => {
  for (const leave of openPages.splice(0)) leave();
});
const pendingTimers = () => process.getActiveResourcesInfo().filter((kind) => kind === 'Timeout').length;

async function openCity(hash = '') {
  const elements = new Map();
  const document = {
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, new Element());
      return elements.get(id);
    },
    createElement: () => new Element(),
    querySelectorAll: () => [],
  };
  const window = new EventTarget();
  let location = new URL('https://example.test/towers/' + hash);
  const entries = [location.href];
  let position = 0;
  const history = {
    pushState(_state, _unused, fragment) {
      location = new URL(fragment, location);
      entries.splice(++position, entries.length, location.href);
    },
  };
  const move = (offset) => {
    position += offset;
    location = new URL(entries[position]);
    window.dispatchEvent(new Event('popstate'));
    window.dispatchEvent(new Event('hashchange'));
  };

  const loaded = Promise.withResolvers();
  const started = Promise.withResolvers();
  let selected;
  let camera;
  let pick;
  const testCityViewer = ({ onSelect }) => {
    pick = onSelect;
    return {
      loadIndex() {
        started.resolve();
        return loaded.promise;
      },
      selectItem(id) { selected = id; },
      focusPlot(id) { camera = id; },
      focusPreset(name) { camera = name; },
      setVisibleIds() {},
    };
  };

  Object.assign(globalThis, {
    document, window, history, testCityViewer,
    fetch: async () => ({ json: async () => index }),
  });
  Object.assign(window, { history });
  for (const target of [globalThis, window]) {
    Object.defineProperty(target, 'location', { configurable: true, get: () => location });
  }
  app.search = String(++run);
  await import(app.href);
  await started.promise;
  const leave = () => window.dispatchEvent(new Event('pagehide'));
  openPages.push(leave);

  return {
    get selected() { return selected; },
    get camera() { return camera; },
    get hash() { return location.hash; },
    get inspector() { return document.getElementById('inspector').children; },
    get caption() { return document.getElementById('replay-caption').textContent; },
    clickCard(id) {
      document.getElementById('plot-list').children
        .find((card) => card.children[0].children[0].textContent === id.toUpperCase()).click();
    },
    pick(id) { pick(id); },
    navigate(fragment) {
      history.pushState(null, '', fragment);
      window.dispatchEvent(new Event('hashchange'));
    },
    back() { move(-1); },
    forward() { move(1); },
    leave,
    async restore() {
      window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }));
      await setImmediate();
    },
    async finishLoading() {
      loaded.resolve();
      await setImmediate();
    },
  };
}

it('keeps the selected p018 card after deferred model loading finishes', async () => {
  const city = await openCity();
  city.clickCard('p018');
  assert.equal(city.selected, 'p018');
  assert.equal(city.camera, 'p018');
  await city.finishLoading();
  assert.equal(city.selected, 'p018');
  assert.equal(city.camera, 'p018');
  assert.equal(city.hash, '#p018');
  assert.equal(city.inspector.find((el) => el.className === 'insp-title').textContent, 'The Braided Archive');
});

it('restores overview and plot history while models are pending, including the p018 deep link', async () => {
  const city = await openCity('#p018');
  assert.equal(city.selected, 'p018');
  assert.equal(city.camera, 'p018');
  city.clickCard('p002');
  city.back();
  assert.equal(city.selected, 'p018');
  city.forward();
  assert.equal(city.selected, 'p002');
  city.navigate('#p018');
  await city.finishLoading();
  assert.equal(city.selected, 'p018');
  assert.equal(city.hash, '#p018');
});

it('keeps the default overview and lets native picks enter history without reframing', async () => {
  const city = await openCity();
  await city.finishLoading();
  assert.equal(city.selected, 'p001');
  assert.equal(city.hash, '');
  city.pick('p018');
  assert.equal(city.selected, 'p018');
  assert.equal(city.hash, '#p018');
  assert.notEqual(city.camera, 'p018');
  city.pick('p018');
  city.back();
  assert.equal(city.hash, '');
  assert.equal(city.selected, 'p001');
  assert.equal(city.camera, 'skyline');
  city.forward();
  assert.equal(city.selected, 'p018');
  assert.equal(city.camera, 'p018');
});

it('uses the accepted title in the inspector alt and replay while retaining ticket text for vacancies', async () => {
  const city = await openCity();
  await city.finishLoading();
  city.clickCard('p018');
  assert.equal(city.inspector.find((el) => el.className === 'insp-preview').alt, 'The Braided Archive preview');
  assert.match(city.caption, /P018 The Braided Archive$/);
  const open = index.items.find((item) => !item.built);
  city.clickCard(open.id);
  assert.equal(city.inspector.find((el) => el.className === 'insp-title').textContent, open.title);
  assert.equal(city.inspector.find((el) => el.className === 'insp-preview').alt, `${open.title} preview`);
  assert.equal(city.inspector.find((el) => el.className === 'insp-summary').textContent, open.detail.summary);
});

it('keeps historical installation titles and handles distinct from published titles and handles', () => {
  const part = index.items.find((item) => item.id === 'p018');
  const replay = makeReplay([part], [
    {
      item_id: 'p018', handle: '@sol-builder', title: 'Withdrawn archive',
      accepted_at: '2025-01-01T00:00:00Z', removed_at: '2025-01-02T00:00:00Z',
    },
  ]);
  assert.equal(replayFrame(replay, 1).event.title, 'Withdrawn archive');
  assert.equal(replayFrame(replay, 1).event.handle, '@sol-builder');
  assert.equal(replayFrame(replay, 1).historical.has('p018'), true);
  assert.equal(replayFrame(replay, 2).ids.has('p018'), false);
  assert.equal(replayFrame(replay, 3).event.title, 'The Braided Archive');
  assert.equal(replayFrame(replay, 3).event.handle, '~sol-builder');
});

it('uses the installed work title only for a surviving event with the same maker identity', () => {
  const accepted = { item_id: archive.id, title: slot.title, handle: archive.builder,
    accepted_at: '2026-12-03T10:42:00Z' };
  const render = (event) => makeReplay([archive], [event]).events[0];
  assert.equal(render(accepted).title, archive.part.title);
  const otherAccount = { ...accepted, handle: '@sol-builder' };
  assert.equal(render(otherAccount).title, slot.title);
  assert.equal(render(otherAccount).handle, otherAccount.handle);
});

it('stops polling the live feed when the page is left and resumes it when restored', async () => {
  const before = pendingTimers();
  const city = await openCity();
  await city.finishLoading();
  assert.equal(pendingTimers(), before + 1, 'the live feed schedules its next poll');
  city.leave();
  assert.equal(pendingTimers(), before, 'leaving the page cancels the scheduled poll');
  await city.restore();
  assert.equal(pendingTimers(), before + 1, 'a page restored from the back/forward cache polls again');
  city.leave();
  assert.equal(pendingTimers(), before);
});
