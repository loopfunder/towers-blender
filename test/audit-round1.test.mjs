import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { inspectGltfGeometry } from '../tools/desk-check/lib/glb-geometry.mjs';
import { createPresenceController } from '../src/presence.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const seedP013 = readFileSync(join(ROOT, 'test/fixtures/p001/part.gltf'), 'utf8');

describe('Independent security audit regressions (towers-blender)', () => {
  it('rejects sheared cancelling node.matrix transforms that explode in Three.js decompose()', () => {
    const doc = JSON.parse(seedP013);
    const origRoots = doc.scenes[0].nodes;
    const c = doc.nodes.length;
    const p = c + 1;
    doc.nodes.push({ name: 's_inv', matrix: [1, 0, 0, 0, -100, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1], children: origRoots });
    doc.nodes.push({ name: 's_pos', matrix: [1, 0, 0, 0, 100, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1], children: [c] });
    doc.scenes[0].nodes = [p];
    assert.equal(inspectGltfGeometry(JSON.stringify(doc)).ok, false);
  });

  it('rejects invisible alpha=0, extreme emissiveStrength, BYTE NORMAL, and oversized material unknown keys', () => {
    const d1 = JSON.parse(seedP013);
    d1.materials[0].alphaMode = 'BLEND';
    d1.materials[0].pbrMetallicRoughness.baseColorFactor = [0.5, 0.5, 0.5, 0];
    assert.equal(inspectGltfGeometry(JSON.stringify(d1)).ok, false);

    const d2 = JSON.parse(seedP013);
    d2.materials[0].extensions = { KHR_materials_emissive_strength: { emissiveStrength: 1e30 } };
    assert.equal(inspectGltfGeometry(JSON.stringify(d2)).ok, false);

    const d3 = JSON.parse(seedP013);
    d3.materials[0].smuggled = 'x'.repeat(20_000);
    assert.equal(inspectGltfGeometry(JSON.stringify(d3)).ok, false);

    const d4 = JSON.parse(seedP013);
    const na = d4.accessors[d4.meshes[0].primitives[0].attributes.NORMAL];
    d4.accessors.push({ bufferView: na.bufferView, byteOffset: na.byteOffset, componentType: 5120, normalized: true, count: na.count, type: 'VEC3' });
    d4.meshes[0].primitives[0].attributes.NORMAL = d4.accessors.length - 1;
    assert.equal(inspectGltfGeometry(JSON.stringify(d4)).ok, false);
  });

  it('aligns desk-check.yml stage with desk/kit.json and links createPresenceController cleanly', () => {
    const wf = readFileSync(join(ROOT, '.github/workflows/desk-check.yml'), 'utf8');
    const kit = JSON.parse(readFileSync(join(ROOT, 'desk/kit.json'), 'utf8'));
    assert.match(wf, new RegExp(`--stage\\s+${kit.stage}\\b`));
    assert.equal(typeof createPresenceController, 'function');
    const appSrc = readFileSync(join(ROOT, 'src/app.js'), 'utf8');
    assert.match(appSrc, /createPresenceController/);
    assert.doesNotMatch(appSrc, /\bcreatePresence\b/);
  });
});
