// Material, UV-set and untrusted-input handling of src/gltf-loader.js.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from '../vendor/three.mjs';
import {
  applyModelTextures,
  loadPartModel,
  mergeModelByMaterial,
  parseEmbeddedGltf,
  parseGlb,
} from '../src/gltf-loader.js';
import { GltfPolicyError } from '../src/gltf-policy.js';
import { renderCaps } from '../src/gpu-budget.js';
import { createPieceStreamer } from '../src/piece-streamer.js';

function png(w, h) {
  const b = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b, 0);
  b.writeUInt32BE(13, 8);
  b.write('IHDR', 12, 'latin1');
  b.writeUInt32BE(w, 16);
  b.writeUInt32BE(h, 20);
  return b;
}

// One indexed triangle with two UV sets, two embedded images and whatever materials a test asks for.
function doc({ materials, textures, extra = {} } = {}) {
  const chunks = [
    Buffer.from(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]).buffer),
    Buffer.from(new Float32Array([0, 0, 1, 0, 0, 1]).buffer),
    Buffer.from(new Float32Array([0.5, 0.5, 1, 0.5, 0.5, 1]).buffer),
    Buffer.from(new Uint16Array([0, 1, 2, 0]).buffer),
    png(256, 256),
    png(128, 128),
  ];
  const bufferViews = [];
  let off = 0;
  for (const c of chunks) { bufferViews.push({ buffer: 0, byteOffset: off, byteLength: c.length }); off += c.length; }
  const bin = Buffer.concat(chunks);
  return {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, TEXCOORD_0: 1, TEXCOORD_1: 2 }, indices: 3, material: 0 }] }],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [0, 0, 0], max: [1, 1, 0] },
      { bufferView: 1, componentType: 5126, count: 3, type: 'VEC2' },
      { bufferView: 2, componentType: 5126, count: 3, type: 'VEC2' },
      { bufferView: 3, componentType: 5123, count: 3, type: 'SCALAR' },
    ],
    bufferViews,
    buffers: [{ byteLength: bin.length, uri: `data:application/octet-stream;base64,${bin.toString('base64')}` }],
    images: [{ bufferView: 4, mimeType: 'image/png' }, { bufferView: 5, mimeType: 'image/png' }],
    textures: textures ?? [{ source: 0 }, { source: 1 }],
    materials: materials ?? [{ name: 'Plain' }],
    ...extra,
  };
}

const decode = async (image, target) => ({ width: target.width, height: target.height });
const firstMesh = (root) => { let m = null; root.traverse((o) => { if (!m && o.isMesh) m = o; }); return m; };

test('a second UV set is loaded and textures that ask for it sample it', async () => {
  const root = parseEmbeddedGltf(doc({
    materials: [{
      name: 'Baked',
      pbrMetallicRoughness: { baseColorTexture: { index: 0 } },
      occlusionTexture: { index: 1, texCoord: 1, strength: 0.7 },
    }],
  }));
  const mesh = firstMesh(root);
  assert.ok(mesh.geometry.getAttribute('uv1'), 'TEXCOORD_1 becomes the uv1 attribute');
  assert.equal(mesh.geometry.getAttribute('uv1').getX(0), 0.5);
  const res = await applyModelTextures(root, { maxDim: 512, decode });
  assert.equal(res.textures, 2, 'a texture on the second UV set is no longer dropped');
  assert.equal(mesh.material.map.channel, 0);
  assert.equal(mesh.material.aoMap.channel, 1);
  assert.equal(mesh.material.aoMapIntensity, 0.7);
});

test('a texture on a UV set the loader does not carry is left off instead of sampling garbage', async () => {
  const root = parseEmbeddedGltf(doc({
    materials: [{ pbrMetallicRoughness: { baseColorTexture: { index: 0, texCoord: 2 } } }],
  }));
  const res = await applyModelTextures(root, { maxDim: 512, decode });
  assert.equal(res.textures, 0);
  assert.equal(firstMesh(root).material.map, null);
});

test('KHR_texture_transform sets offset, scale, rotation and may switch the UV set', async () => {
  const root = parseEmbeddedGltf(doc({
    materials: [{
      pbrMetallicRoughness: {
        baseColorTexture: { index: 0, extensions: { KHR_texture_transform: { offset: [0.25, 0.5], scale: [4, 2], rotation: 0.3, texCoord: 1 } } },
      },
      normalTexture: { index: 0, extensions: { KHR_texture_transform: { scale: [8, 8] } } },
    }],
    extra: { extensionsUsed: ['KHR_texture_transform'] },
  }));
  await applyModelTextures(root, { maxDim: 512, decode });
  const { map, normalMap } = firstMesh(root).material;
  assert.deepEqual(map.offset.toArray(), [0.25, 0.5]);
  assert.deepEqual(map.repeat.toArray(), [4, 2]);
  assert.equal(map.rotation, 0.3);
  assert.equal(map.channel, 1, 'the transform texCoord overrides the textureInfo one');
  assert.notEqual(map, normalMap, 'same image, different transform: separate textures');
  assert.deepEqual(normalMap.repeat.toArray(), [8, 8]);
  assert.deepEqual(normalMap.offset.toArray(), [0, 0]);
  assert.equal(normalMap.channel, 0);
});

test('emissive strength scales the emissive colour', () => {
  const root = parseEmbeddedGltf(doc({
    materials: [{ emissiveFactor: [1, 0.5, 0.25], extensions: { KHR_materials_emissive_strength: { emissiveStrength: 5.5 } } }],
  }));
  const mat = firstMesh(root).material;
  assert.equal(mat.emissiveIntensity, 5.5);
  assert.ok(Math.abs(mat.emissive.g - 0.5) < 1e-6);
});

test('clearcoat materials become physical materials with the glTF coat values', async () => {
  const root = parseEmbeddedGltf(doc({
    materials: [
      {
        name: 'Enamel',
        pbrMetallicRoughness: { baseColorTexture: { index: 0 }, roughnessFactor: 0.6 },
        extensions: { KHR_materials_clearcoat: { clearcoatFactor: 0.45, clearcoatRoughnessFactor: 0.16, clearcoatTexture: { index: 1 }, clearcoatRoughnessTexture: { index: 1 } } },
      },
      { name: 'Plain' },
    ],
  }));
  const mat = firstMesh(root).material;
  assert.equal(mat.isMeshPhysicalMaterial, true);
  assert.equal(mat.clearcoat, 0.45);
  assert.equal(mat.clearcoatRoughness, 0.16);
  await applyModelTextures(root, { maxDim: 512, decode });
  assert.ok(mat.clearcoatMap, 'coat strength texture attached');
  assert.equal(mat.clearcoatMap, mat.clearcoatRoughnessMap, 'one image, one texture');
  assert.notEqual(mat.clearcoatMap.colorSpace, THREE.SRGBColorSpace);
  assert.ok(mat.map);

  const plain = parseEmbeddedGltf(doc({ materials: [{ name: 'Plain', pbrMetallicRoughness: { roughnessFactor: 0.4 } }] }));
  assert.equal(firstMesh(plain).material.isMeshPhysicalMaterial, undefined, 'no coat: the cheaper standard material');
});

test('merging keeps the second UV set', () => {
  const two = doc({ materials: [{ name: 'Baked' }] });
  two.nodes = [{ children: [1, 2] }, { mesh: 0 }, { mesh: 0, translation: [5, 0, 0] }];
  const root = mergeModelByMaterial(parseEmbeddedGltf(two));
  const mesh = firstMesh(root);
  assert.equal(mesh.geometry.getAttribute('uv1').count, 6);
  assert.equal(mesh.geometry.getAttribute('uv1').getX(3), 0.5);
});

// ---- untrusted input ------------------------------------------------------------------------

const refused = (mutate) => {
  const d = doc();
  mutate(d);
  assert.throws(() => parseEmbeddedGltf(JSON.stringify(d)), GltfPolicyError);
  assert.throws(() => parseEmbeddedGltf(d), GltfPolicyError, 'a pre-parsed document gets the same checks');
};

test('accessors without data, sparse accessors and accessors that overrun their view are refused', () => {
  refused((d) => { delete d.accessors[0].bufferView; });
  refused((d) => { d.accessors[1].sparse = { count: 1, indices: { bufferView: 3, componentType: 5123 }, values: { bufferView: 1 } }; });
  refused((d) => { d.accessors[0].count = 4; });
  refused((d) => { d.accessors[1].byteOffset = 8; });
});

test('out-of-range accessor, bufferView and child indices are refused', () => {
  refused((d) => { d.meshes[0].primitives[0].attributes.NORMAL = 9; });
  refused((d) => { d.meshes[0].primitives[0].indices = 4; });
  refused((d) => { d.accessors[0].bufferView = 17; });
  refused((d) => { d.bufferViews[0].byteLength = 1e6; });
  refused((d) => { d.nodes[0].children = [3]; });
});

test('node cycles and very deep chains are refused', () => {
  refused((d) => { d.nodes = [{ children: [1] }, { children: [0] }]; });
  refused((d) => { d.nodes = [{ children: [1] }, { children: [2] }, { children: [1] }]; });
  refused((d) => {
    d.nodes = Array.from({ length: 80 }, (_, i) => (i < 79 ? { children: [i + 1] } : { mesh: 0 }));
  });
});

test('external resources are refused; only embedded data is read', () => {
  refused((d) => { d.buffers[0].uri = 'https://example.com/evil.bin'; });
  refused((d) => { d.buffers[0].uri = '//example.com/evil.bin'; });
  refused((d) => { d.images[0] = { uri: 'https://example.com/tracker.png' }; });
  refused((d) => { d.images[0] = { uri: 'javascript:alert(1)' }; });
  refused((d) => { d.images[0] = { uri: '../../../other-project/secret.png' }; });
  refused((d) => { d.images[0] = { uri: 'data:text/html;base64,PGgxPg==' }; });
  // A same-origin relative image is allowed by the policy but never fetched by this loader.
  const d = doc({ materials: [{ pbrMetallicRoughness: { baseColorTexture: { index: 0 } } }] });
  d.images[0] = { uri: 'textures/albedo.png' };
  const root = parseEmbeddedGltf(d);
  assert.ok(firstMesh(root));
});

test('a GLB is bounds-checked before it is read', () => {
  assert.throws(() => parseGlb(new Uint8Array(12).buffer), GltfPolicyError);
  const json = Buffer.from(JSON.stringify({ asset: { version: '2.0' }, scenes: [{ nodes: [0] }], nodes: [{}] }));
  const pad = Buffer.alloc((4 - (json.length % 4)) % 4, 0x20);
  const head = Buffer.alloc(20);
  head.writeUInt32LE(0x46546c67, 0);
  head.writeUInt32LE(2, 4);
  head.writeUInt32LE(20 + json.length + pad.length + 1000, 8); // claims more bytes than it has
  head.writeUInt32LE(json.length + pad.length, 12);
  head.writeUInt32LE(0x4e4f534a, 16);
  assert.throws(() => parseGlb(Buffer.concat([head, json, pad]).buffer), GltfPolicyError);
});

test('a refused piece fails alone and keeps its placeholder while the others load', async () => {
  const good = JSON.stringify(doc());
  const bad = doc();
  bad.buffers[0].uri = 'https://example.com/evil.bin';
  const bodies = { 'parts/a/part.gltf': good, 'parts/b/part.gltf': JSON.stringify(bad), 'parts/c/part.gltf': good };
  const realFetch = globalThis.fetch;
  const errors = [];
  const error = console.error;
  globalThis.fetch = async (url) => ({ ok: true, text: async () => bodies[url] });
  console.error = (...args) => errors.push(args);
  try {
    const caps = renderCaps({});
    const streamer = createPieceStreamer({ caps, ops: { loadModel: (url) => loadPartModel(url, { merge: true }), applyTextures: async () => ({ textures: 0, bytes: 0 }) } });
    const scene = new THREE.Group();
    for (const [i, id] of ['a', 'b', 'c'].entries()) {
      const holder = new THREE.Group();
      holder.position.set(i * 3, 0, 0);
      scene.add(holder);
      streamer.add({ id, url: `parts/${id}/part.gltf`, holder, center: [i * 3, 0, 0], radius: 1 });
    }
    streamer.update({ eye: [3, 2, 10] }, { force: true });
    await streamer.settle();
    assert.equal(streamer.tierOf('a'), 'full');
    assert.equal(streamer.tierOf('c'), 'full');
    assert.equal(streamer.tierOf('b'), 'proxy');
    assert.equal(streamer.stats().failed, 1);
    assert.ok(errors.some((args) => args.some((a) => a instanceof GltfPolicyError)), 'the refusal is reported');
    streamer.dispose();
  } finally {
    globalThis.fetch = realFetch;
    console.error = error;
  }
});
