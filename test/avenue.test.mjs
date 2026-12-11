import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createCityViewer, fallbackCatalogFromIndex } from '../src/shared-viewer.js';
import { readFileSync } from 'node:fs';

test('street-side opening looks at the built district even with only the first row filled', async () => {
  const index = JSON.parse(readFileSync('parts/index.json'));
  const catalog = fallbackCatalogFromIndex(index);
  let options;
  const viewer = createCityViewer({
    container: { clientWidth: 920, clientHeight: 540 },
    mountViewer: async (_, o) => {
      options = o;
      return { dispose() {} };
    },
  });
  await viewer.loadIndex(index, catalog);
  assert.ok(options.camera?.target);
  assert.ok(options.camera.target[2] <= -168);
  assert.ok(options.camera.distance < 240 && options.camera.distance > 60);
  viewer.dispose();
});
