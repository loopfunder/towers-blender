import test from 'node:test';
import assert from 'node:assert/strict';
import { createCityViewer, mergeCatalogIntoIndex, towerCamera } from '../src/shared-viewer.js';
import { plotCenter } from '../src/city-grid.js';

test('the published catalog id and the Desk item_id both carry the maker and piece link', async () => {
  const rows = [{ id: 'p008', maker: '~a' }, { item_id: 'p012', maker: '~b' }];
  const catalog = { pieces: rows.map((p) => ({ ...p, title: 'Tower', size_m: [24, 60, 24] })) };
  const index = mergeCatalogIntoIndex({ items: [{ id: 'p008' }, { id: 'p012' }] }, catalog);
  assert.deepEqual(index.items.map((x) => x.builder), ['~a', '~b']);
  const cameras = [];
  let mounted;
  const viewer = createCityViewer({
    container: { clientWidth: 340, clientHeight: 420 },
    mountViewer: async (el, options) => {
      mounted = options.catalog;
      return { focus() {}, setCamera(pose) { cameras.push(pose); }, dispose() {} };
    },
  });
  viewer.focusPlot('p008');
  await viewer.loadIndex(index, catalog);
  viewer.focusPreset('high');
  viewer.focusPlot('p008');
  assert.deepEqual(cameras.at(-1), cameras[0], 'previous camera must not turn the model away');
  assert.ok(cameras[0].azimuth > 20, 'show the windmill sails');
  assert.ok(mounted.pieces[0].piece_url.endsWith('/p008'));
  assert.ok(mounted.pieces[1].piece_url.endsWith('/p012'));
  viewer.dispose();
});

test('three-quarter camera reserves room for the active credit on phones and desktops', () => {
  for (const aspect of [890 / 540, 340 / 420, 270 / 420]) {
    for (const [id, size] of [['p007', [22, 24, 22]], ['p008', [24, 62, 24]], ['p009', [29, 85, 29]]]) {
      const { azimuth, elevation, target, distance, fov } = towerCamera(id, size, aspect);
      const a = azimuth * Math.PI / 180;
      const e = elevation * Math.PI / 180;
      const t = Math.tan(fov * Math.PI / 360);
      const center = plotCenter(id);
      assert.deepEqual([target[0], target[2]], [center.x, center.z]);
      for (const x of [-size[0] / 2, size[0] / 2]) {
        for (const y of [-target[1], size[1] - target[1]]) {
          for (const z of [-size[2] / 2, size[2] / 2]) {
            const along = x * Math.sin(a) + z * Math.cos(a);
            const depth = distance - along * Math.cos(e) - y * Math.sin(e);
            const px = (x * Math.cos(a) - z * Math.sin(a)) / (depth * t * aspect);
            const py = (y * Math.cos(e) - along * Math.sin(e)) / (depth * t);
            assert.ok(depth > 0 && Math.abs(px) < 0.96 && py > -0.70 && py < 0.88);
          }
        }
      }
    }
  }
  assert.equal(towerCamera('p008', undefined, 1), null);
  assert.equal(towerCamera('p008', [24, 60, 24], NaN), null);
});
