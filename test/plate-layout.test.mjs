import test from 'node:test';
import assert from 'node:assert/strict';
import { declutterPlates } from '../src/plate-layout.js';

test('overlapping labels: the nearest one shows, the selected one always shows', () => {
  const plates = [
    { id: 'far', x: 100, y: 100, w: 120, h: 30, depth: 0.9 },
    { id: 'near', x: 110, y: 104, w: 120, h: 30, depth: 0.2 },
    { id: 'apart', x: 400, y: 100, w: 120, h: 30, depth: 0.95 },
  ];
  assert.deepEqual([...declutterPlates(plates)].sort(), ['apart', 'near']);
  plates[0].pinned = true;
  assert.deepEqual([...declutterPlates(plates)].sort(), ['apart', 'far']);
  assert.equal(declutterPlates([]).size, 0);
  const stack = Array.from({ length: 30 }, (_, i) => ({ id: `p${i}`, x: 200 + i, y: 200, w: 140, h: 34, depth: i }));
  assert.deepEqual([...declutterPlates(stack)], ['p0']);
});

test('camera presets follow the towers that exist', async () => {
  const { framePresets, plotCenter } = await import('../src/city-grid.js');
  assert.equal(framePresets([]), null, 'nothing built: caller keeps its fixed presets');
  const built = ['p004', 'p005', 'p006', 'p008', 'p009'].map((id, i) => ({ ...plotCenter(id), height: 30 + i * 6 }));
  const tanV = Math.tan((42 * Math.PI) / 360);
  for (const aspect of [0.8, 1.65, 2.2]) {
    const p = framePresets(built, aspect);
    for (const name of ['skyline', 'high', 'avenue', 'belfry']) {
      assert.ok(p[name].pos.every(Number.isFinite) && p[name].target.every(Number.isFinite), name);
      assert.ok(p[name].pos[1] > 1.6, `${name} camera is above the street`);
    }
    // every built tower base and top is inside the skyline view cone
    const { pos, target } = p.skyline;
    const f = target.map((v, i) => v - pos[i]);
    const fl = Math.hypot(...f);
    for (const t of built) {
      for (const y of [0, t.height]) {
        const d = [t.x - pos[0], y - pos[1], t.z - pos[2]];
        const along = (d[0] * f[0] + d[1] * f[1] + d[2] * f[2]) / fl;
        const off = Math.sqrt(Math.max(0, d[0] ** 2 + d[1] ** 2 + d[2] ** 2 - along ** 2));
        assert.ok(along > 0 && off / along <= tanV * Math.max(1, aspect) , `tower at ${t.x} in view at aspect ${aspect}`);
      }
    }
    assert.equal(p.belfry.target[0], built[4].x, 'belfry looks at the tallest tower');
  }
  const one = framePresets([{ x: 0, z: 0, height: 40 }]);
  assert.ok(Math.hypot(one.skyline.pos[0], one.skyline.pos[2]) >= 60, 'a single tower is not framed from inside itself');
});
