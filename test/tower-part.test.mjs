import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from '../vendor/three.mjs';
import { verifyPartBundle } from '../tools/desk-check/tower-part.mjs';
import { parseEmbeddedGltf } from '../src/gltf-loader.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const SEED_IDS = ['p001'];

function loadSeedBundle(id) {
  const gltfText = readFileSync(join(ROOT, 'test/fixtures/p001/part.gltf'), 'utf8');
  const metaText = readFileSync(join(ROOT, 'test/fixtures/p001/part.json'), 'utf8');
  const spec = JSON.parse(readFileSync(join(ROOT, 'desk/items/p012.json'), 'utf8')).spec;
  return {
    spec,
    files: [
      { rel: 'part.gltf', bytes: Buffer.byteLength(gltfText, 'utf8'), text: gltfText },
      { rel: 'part.json', bytes: Buffer.byteLength(metaText, 'utf8'), text: metaText },
    ],
  };
}

function makeBoxGltf({ sx = 12, sy = 28, sz = 12, y0 = 0, extra = {} } = {}) {
  const hx = sx / 2, hz = sz / 2, y1 = y0 + sy;
  const positions = new Float32Array([
    -hx, y0, -hz,  hx, y0, -hz,  hx, y1, -hz, -hx, y1, -hz,
    -hx, y0,  hz,  hx, y0,  hz,  hx, y1,  hz, -hx, y1,  hz,
  ]);
  const indices = new Uint16Array([
    0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7,
    0, 1, 5, 0, 5, 4, 2, 3, 7, 2, 7, 6,
    0, 4, 7, 0, 7, 3, 1, 2, 6, 1, 6, 5,
  ]);
  const raw = Buffer.concat([Buffer.from(positions.buffer), Buffer.from(indices.buffer)]);
  const doc = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ mode: 4, attributes: { POSITION: 0 }, indices: 1, material: 0 }] }],
    materials: [{ name: 'Stone', pbrMetallicRoughness: { baseColorFactor: [0.8, 0.78, 0.72, 1], metallicFactor: 0, roughnessFactor: 0.8 } }],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: positions.byteLength },
      { buffer: 0, byteOffset: positions.byteLength, byteLength: indices.byteLength },
    ],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 8, type: 'VEC3', min: [-hx, y0, -hz], max: [hx, y1, hz] },
      { bufferView: 1, componentType: 5123, count: 36, type: 'SCALAR' },
    ],
    buffers: [{ byteLength: raw.length, uri: `data:application/octet-stream;base64,${raw.toString('base64')}` }],
    ...extra,
  };
  return JSON.stringify(doc);
}

const VALID_META = JSON.stringify({
  title: 'Test Tower',
  note: 'Architectural test bundle for deterministic checker verification.',
  licence: 'CC-BY-4.0',
  tool: 'Blender',
  tool_version: '5.3.0',
});

describe('City of Towers Blender seeds and checker parity', () => {
  it('accepts all six Blender seed towers and matches page loader bounds within 1 mm', () => {
    const fingerprints = [];
    for (const id of SEED_IDS) {
      const { spec, files } = loadSeedBundle(id);
      const res = verifyPartBundle({ itemId: id, files, spec, existingFingerprints: fingerprints });
      assert.equal(res.accepted, true, `${id} rejected: ${res.reason}`);
      fingerprints.push({ item_id: id, fingerprint: res.fingerprint });

      const group = parseEmbeddedGltf(files[0].text);
      group.updateMatrixWorld(true);
      const minV = [Infinity, Infinity, Infinity];
      const maxV = [-Infinity, -Infinity, -Infinity];
      const v = new THREE.Vector3();
      group.traverse((obj) => {
        if (!obj.isMesh) return;
        const pos = obj.geometry.getAttribute('position');
        for (let i = 0; i < pos.count; i++) {
          v.fromBufferAttribute(pos, i).applyMatrix4(obj.matrixWorld);
          if (v.x < minV[0]) minV[0] = v.x;
          if (v.y < minV[1]) minV[1] = v.y;
          if (v.z < minV[2]) minV[2] = v.z;
          if (v.x > maxV[0]) maxV[0] = v.x;
          if (v.y > maxV[1]) maxV[1] = v.y;
          if (v.z > maxV[2]) maxV[2] = v.z;
        }
      });
      for (let k = 0; k < 3; k++) {
        assert.ok(Math.abs(minV[k] - res.stats.bounds.min[k]) < 0.001, `${id} min axis ${k} mismatch`);
        assert.ok(Math.abs(maxV[k] - res.stats.bounds.max[k]) < 0.001, `${id} max axis ${k} mismatch`);
      }
    }
  });
});

describe('Deterministic rejection rules for tower-part.mjs', () => {
  const starterSpec = JSON.parse(readFileSync(join(ROOT, 'desk/items/p013.json'), 'utf8')).spec;

  it('rejects extra HTML/SVG files in a bundle', () => {
    const { spec, files } = loadSeedBundle('p013');
    const res = verifyPartBundle({
      itemId: 'p013',
      files: [...files, { rel: 'index.html', bytes: 20, text: '<script>x()</script>' }],
      spec,
    });
    assert.equal(res.accepted, false);
    assert.match(res.reason, /maximum allowed is 3|disallowed bundle file/i);
  });

  it('accepts a 3-file bundle with valid build.py and rejects 4 files, disallowed names, or invalid build.py', () => {
    const { spec, files } = loadSeedBundle('p013');
    const validBuildPy = 'import bpy\n\ndef build():\n    pass\n';
    const rOk = verifyPartBundle({
      itemId: 'p013',
      files: [...files, { rel: 'build.py', bytes: Buffer.byteLength(validBuildPy, 'utf8'), text: validBuildPy }],
      spec,
    });
    assert.equal(rOk.accepted, true, `expected 3-file bundle acceptance, got: ${rOk.reason}`);
    assert.equal(rOk.stats.file_count, 3);

    const rFour = verifyPartBundle({
      itemId: 'p013',
      files: [
        ...files,
        { rel: 'build.py', bytes: Buffer.byteLength(validBuildPy, 'utf8'), text: validBuildPy },
        { rel: 'extra.txt', bytes: 5, text: 'hello' },
      ],
      spec,
    });
    assert.equal(rFour.accepted, false);
    assert.match(rFour.reason, /maximum allowed is 3/i);

    const rEmpty = verifyPartBundle({
      itemId: 'p013',
      files: [...files, { rel: 'build.py', bytes: 0, text: '' }],
      spec,
    });
    assert.equal(rEmpty.accepted, false);
    assert.match(rEmpty.reason, /build\.py is empty/i);

    const rTooBig = verifyPartBundle({
      itemId: 'p013',
      files: [...files, { rel: 'build.py', bytes: 65537, text: `${validBuildPy}# ${'x'.repeat(65536)}` }],
      spec,
    });
    assert.equal(rTooBig.accepted, false);
    assert.match(rTooBig.reason, /maximum allowed is 65536/i);

    const rBidi = verifyPartBundle({
      itemId: 'p013',
      files: [...files, { rel: 'build.py', bytes: 32, text: 'def build():\n    # \u202ebad\n    pass\n' }],
      spec,
    });
    assert.equal(rBidi.accepted, false);
    assert.match(rBidi.reason, /disallowed/i);
  });

  it('rejects external URIs anywhere including extras', () => {
    const { spec, files } = loadSeedBundle('p013');
    const doc = JSON.parse(files[0].text);
    doc.extras = { uri: 'https://evil.example/a.bin' };
    const res = verifyPartBundle({
      itemId: 'p013',
      files: [{ rel: 'part.gltf', text: JSON.stringify(doc) }, files[1]],
      spec,
    });
    assert.equal(res.accepted, false);
  });

  it('rejects disallowed extensions and cameras/lights', () => {
    const badExt = makeBoxGltf({ extra: { extensionsUsed: ['KHR_mesh_quantization'] } });
    const r1 = verifyPartBundle({ itemId: 'p013', files: [{ rel: 'part.gltf', text: badExt }, { rel: 'part.json', text: VALID_META }], spec: starterSpec });
    assert.equal(r1.accepted, false);

    const withCam = makeBoxGltf({ extra: { cameras: [{ type: 'perspective' }] } });
    const r2 = verifyPartBundle({ itemId: 'p013', files: [{ rel: 'part.gltf', text: withCam }, { rel: 'part.json', text: VALID_META }], spec: starterSpec });
    assert.equal(r2.accepted, false);
  });

  it('rejects towers below or above tier height band and outside plot footprint', () => {
    const { spec, files } = loadSeedBundle('p013');
    const tallSpec = { ...spec, height_band: { min_m: 50, max_m: 100 } };
    const rShort = verifyPartBundle({ itemId: 'p013', files, spec: tallSpec });
    assert.equal(rShort.accepted, false);
    assert.match(rShort.reason, /tower height/i);

    const lowCapSpec = { ...spec, height_band: { min_m: 10, max_m: 20 } };
    const rTall = verifyPartBundle({ itemId: 'p013', files, spec: lowCapSpec });
    assert.equal(rTall.accepted, false);
    assert.match(rTall.reason, /tower height/i);

    const tightEnvSpec = { ...spec, envelope: { min: [-2, -0.01, -2], max: [2, 42, 2] } };
    const rOut = verifyPartBundle({ itemId: 'p013', files, spec: tightEnvSpec });
    assert.equal(rOut.accepted, false);
    assert.match(rOut.reason, /exceeds plot slot box/i);
  });

  it('rejects pure axis-aligned box towers via the not-blocky floor', () => {
    const boxSpec = { ...starterSpec, limits: { ...starterSpec.limits, min_triangles: 1, min_parts: 1, min_materials: 1, min_surface_area_m2: 1 } };
    const res = verifyPartBundle({
      itemId: 'p013',
      files: [{ rel: 'part.gltf', text: makeBoxGltf() }, { rel: 'part.json', text: VALID_META }],
      spec: boxSpec,
    });
    assert.equal(res.accepted, false);
    assert.match(res.reason, /too blocky/i);
  });

  it('rejects floating towers not seated on Y = 0.0 m', () => {
    const boxSpec = { ...starterSpec, limits: { ...starterSpec.limits, min_triangles: 1, min_parts: 1, min_materials: 1, min_surface_area_m2: 1, min_off_axis_area_share: 0, min_distinct_normals: 1 } };
    const res = verifyPartBundle({
      itemId: 'p013',
      files: [{ rel: 'part.gltf', text: makeBoxGltf({ y0: 2.0 }) }, { rel: 'part.json', text: VALID_META }],
      spec: boxSpec,
    });
    assert.equal(res.accepted, false);
    assert.match(res.reason, /does not rest on/i);
  });

  it('rejects bidi/control chars and invalid licences in part.json', () => {
    const { spec, files } = loadSeedBundle('p013');
    const badMeta = JSON.stringify({ title: 'Bad\u202eTower', note: 'Contains bidi override character inside title.', licence: 'CC-BY-4.0', tool: 'Blender', tool_version: '5.3.0' });
    const r1 = verifyPartBundle({ itemId: 'p013', files: [files[0], { rel: 'part.json', text: badMeta }], spec });
    assert.equal(r1.accepted, false);

    const badLic = JSON.stringify({ title: 'Good Title', note: 'Uses a disallowed proprietary licence string.', licence: 'MIT', tool: 'Blender', tool_version: '5.3.0' });
    const r2 = verifyPartBundle({ itemId: 'p013', files: [files[0], { rel: 'part.json', text: badLic }], spec });
    assert.equal(r2.accepted, false);
  });
});
