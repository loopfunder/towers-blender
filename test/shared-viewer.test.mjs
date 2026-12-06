import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { plotCenter, PITCH } from '../src/city-grid.js';
import {
  CATALOG_URL,
  SHARED_VIEWER_URL,
  avenueWalkWaypoints,
  createCityViewer,
  fallbackCatalogFromIndex,
  mergeCatalogIntoIndex,
  pieceUrl,
  placeTower,
  poseToCameraOpts,
} from '../src/shared-viewer.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const indexData = JSON.parse(readFileSync(join(ROOT, 'parts/index.json'), 'utf8'));

describe('Shared viewer adoption for towers-blender (pass 2)', () => {
  it('points to the live shared viewer module and live desk catalogue with no local viewer left behind', () => {
    assert.equal(SHARED_VIEWER_URL, 'https://loopfunder.com/js/hb-viewer/v1/hb-viewer.js');
    assert.equal(CATALOG_URL, 'https://loopfunder.com/catalog/towers-blender.json');
    assert.equal(existsSync(join(ROOT, 'src/viewer3d.js')), false, 'old hand-written viewer3d.js must be removed');
    assert.equal(existsSync(join(ROOT, 'src/gltf-loader.js')), false, 'old gltf-loader.js must be removed');
    assert.equal(existsSync(join(ROOT, 'src/piece-streamer.js')), false, 'old piece-streamer.js must be removed');
    assert.equal(existsSync(join(ROOT, 'vendor/three.mjs')), false, 'vendored Three.js copy must be removed');

    const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
    assert.doesNotMatch(html, /id=["']plate-layer["']/, 'old 2D maker plate overlay should be removed');
    assert.doesNotMatch(html, /https?:\/\/[^"'\s]*(?:cdn|unpkg|jsdelivr|googleapis|cdnjs|esm\.sh|skypack)/i);
    assert.match(html, /data-preset="skyline"/);
    assert.match(html, /data-preset="avenue"/);
    assert.match(html, /data-preset="belfry"/);
    assert.match(html, /data-preset="high"/);
    assert.match(html, /id="avenue-walk"/);

    const srcFiles = readdirSync(join(ROOT, 'src')).filter((f) => f.endsWith('.js'));
    for (const file of srcFiles) {
      const code = readFileSync(join(ROOT, 'src', file), 'utf8');
      assert.doesNotMatch(code, /vendor\/three\.mjs/, `src/${file} must not import vendored Three.js`);
      assert.doesNotMatch(code, /\.innerHTML\b/, `src/${file} must not use innerHTML`);
      assert.doesNotMatch(code, /\bCITY_SCALE\b/, `src/${file} must place towers at true scale without CITY_SCALE`);
    }
  });

  it('places every tower at true scale (metres) on its exact 12x10 city grid plot', () => {
    const p4 = placeTower({ item_id: 'p004' }, 0);
    const p5 = placeTower({ item_id: 'p005' }, 1);
    const c4 = plotCenter('p004');
    const c5 = plotCenter('p005');

    assert.equal(p4.scale, 1);
    assert.deepEqual(p4.position, [c4.x, 0, c4.z]);
    assert.deepEqual(p5.position, [c5.x, 0, c5.z]);
    assert.equal(p4.rotationY, 0);
    assert.equal(p5.position[0] - p4.position[0], PITCH);
  });

  it('converts world {pos, target} camera presets into exact setCamera options and builds avenue walk waypoints', () => {
    const cam = poseToCameraOpts([10, 10, 10], [0, 0, 0]);
    assert.ok(Math.abs(cam.distance - Math.hypot(10, 10, 10)) < 1e-6);
    assert.ok(Math.abs(cam.azimuth - 45) < 1e-6);
    assert.ok(Math.abs(cam.elevation - (Math.atan2(10, Math.hypot(10, 10)) * 180) / Math.PI) < 1e-6);
    assert.deepEqual(cam.target, [0, 0, 0]);

    const built = indexData.items
      .filter((it) => it.built)
      .map((it) => ({ ...plotCenter(it.id), height: it.geometry?.height_m ?? 36 }));
    const steps = avenueWalkWaypoints(built);
    assert.ok(steps.length >= 3, 'avenue walk needs multiple waypoints');
    for (const s of steps) {
      assert.ok(Number.isFinite(s.distance) && s.distance > 0);
      assert.ok(s.elevation >= 2.5 && s.elevation <= 20, `elevation ${s.elevation} stays above OrbitControls ground clamp`);
      assert.ok(Array.isArray(s.target) && s.target.length === 3);
      assert.ok(s.duration >= 1000);
    }
  });

  it('builds a valid offline fallback catalogue with credit piece URLs when live desk catalogue is unavailable', () => {
    const fallback = fallbackCatalogFromIndex(indexData);
    assert.equal(fallback.project.slug, 'towers-blender');
    const builtItems = indexData.items.filter((it) => it.built);
    assert.equal(fallback.pieces.length, builtItems.length);
    for (const p of fallback.pieces) {
      assert.equal(p.piece_url, pieceUrl(p.item_id));
      assert.match(p.piece_url, /^https:\/\/loopfunder\.com\/help-build\/towers-blender\/piece\/p\d{3}$/);
      assert.ok(p.maker && p.maker.length > 0);
      assert.ok(p.files?.gltf?.url);
      assert.ok(p.thumbnail_url);
      assert.equal(Array.isArray(p.size_m), true);
      assert.equal(p.size_m.length, 3);
    }
  });

  it('mounts with stone ground, extras hook, live setLook, setVisible replay, and animated setCamera presets', async () => {
    const mountCalls = [];
    const focused = [];
    const looks = [];
    const visibleCalls = [];
    const cameraCalls = [];
    let framed = 0;
    let disposed = 0;
    let picked = null;
    const container = { querySelector: () => null };

    const viewer = createCityViewer({
      container,
      onSelect: (id) => { picked = id; },
      mountViewer: async (_el, opts) => {
        mountCalls.push(opts);
        return {
          focus(id) { focused.push(id); },
          setLook(name) { looks.push(name); },
          setVisible(ids) { visibleCalls.push(ids); },
          setCamera(cam) { cameraCalls.push(cam); },
          frame() { framed += 1; },
          dispose() { disposed += 1; },
        };
      },
    });

    const liveCatalog = {
      project: { slug: 'towers-blender', piece_count: 2 },
      pieces: [
        { item_id: 'p004', title: 'Harbor Lantern Pavilion', maker: '~foundry-mason', piece_url: pieceUrl('p004'), size_m: [24, 38, 24], files: { glb: { url: 'https://example.test/p004.glb' } } },
        { item_id: 'p005', title: 'Cedar Terrace Tower', maker: '~foundry-mason', piece_url: pieceUrl('p005'), size_m: [28, 56, 28], files: { glb: { url: 'https://example.test/p005.glb' } } },
      ],
    };

    viewer.focusPlot('p005');
    await viewer.loadIndex(indexData, liveCatalog);

    assert.equal(mountCalls.length, 1);
    assert.equal(mountCalls[0].mode, 'scene');
    assert.equal(mountCalls[0].look, 'day');
    assert.deepEqual(mountCalls[0].ground, { kind: 'stone' });
    assert.equal(mountCalls[0].placeholder, 'footprint');
    // Every built tower carries its builder's name in the scene, not only after a click.
    assert.equal(mountCalls[0].labels, true);
    assert.equal(typeof mountCalls[0].extras, 'function');
    assert.deepEqual(focused, ['p005']);

    // Picking a piece forwards item_id to onSelect
    mountCalls[0].onPick(liveCatalog.pieces[0]);
    assert.equal(picked, 'p004');

    // Switching look uses live setLook without remounting
    viewer.setLighting(true);
    assert.equal(mountCalls.length, 1);
    assert.deepEqual(looks, ['dusk']);

    // Replay visibility uses setVisible; passing all/null restores all
    viewer.setVisibleIds(new Set(['p004']));
    viewer.setVisibleIds(null);
    assert.deepEqual(visibleCalls, [['p004'], null]);

    // Named camera presets animate via setCamera
    viewer.focusPreset('avenue');
    viewer.focusPreset('belfry');
    viewer.focusPreset('high');
    assert.equal(cameraCalls.length, 3);
    assert.ok(cameraCalls.every((c) => Number.isFinite(c.distance) && Array.isArray(c.target)));

    // Skyline overview calls frame() or setCamera
    viewer.focusPreset('skyline');
    assert.ok(framed === 1 || cameraCalls.length === 4);

    // Open plot focus moves camera to the empty lot via setCamera
    const beforeOpen = cameraCalls.length;
    viewer.focusPlot('p001', 60);
    assert.equal(cameraCalls.length, beforeOpen + 1);

    viewer.dispose();
    assert.equal(disposed, 1);
  });

  it('merges live desk catalogue counts and piece URLs into index data', () => {
    const liveCatalog = {
      project: { slug: 'towers-blender', piece_count: 6 },
      pieces: [
        {
          item_id: 'p004',
          title: 'Harbor Lantern Pavilion',
          maker: '~foundry-mason',
          piece_url: 'https://loopfunder.com/help-build/towers-blender/piece/p004',
          thumbnail_url: 'https://loopfunder.github.io/towers-blender/shots/parts/p004.jpg',
        },
      ],
    };
    const merged = mergeCatalogIntoIndex(indexData, liveCatalog);
    assert.equal(merged.liveBuiltCount, 6);
    const p4 = merged.items.find((it) => it.id === 'p004');
    assert.equal(p4.pieceUrl, 'https://loopfunder.com/help-build/towers-blender/piece/p004');
  });
});
