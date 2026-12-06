import test from 'node:test';
import assert from 'node:assert/strict';
import { placeTower } from '../src/shared-viewer.js';
import { PLOT_SIZE, PITCH } from '../src/city-grid.js';

test('shared viewer placements keep every plot separated by the 12 m avenue gap at true scale', () => {
  const plots = ['p001', 'p002', 'p004', 'p005', 'p013', 'p014'];
  const placements = plots.map((id, i) => placeTower({ item_id: id }, i));
  for (let i = 0; i < placements.length; i++) {
    assert.equal(placements[i].scale, 1);
    for (let j = i + 1; j < placements.length; j++) {
      const dx = placements[i].position[0] - placements[j].position[0];
      const dz = placements[i].position[2] - placements[j].position[2];
      const dist = Math.hypot(dx, dz);
      assert.ok(dist >= PITCH - 1e-6, `${plots[i]} and ${plots[j]} overlap`);
      assert.ok(dist > PLOT_SIZE, `${plots[i]} and ${plots[j]} lack avenue separation`);
    }
  }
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
