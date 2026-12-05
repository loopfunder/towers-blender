import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from '../vendor/three.mjs';
import { detectDevice, estimatePieceTextureBytes, renderCaps } from '../src/gpu-budget.js';
import { createPieceStreamer } from '../src/piece-streamer.js';
import { applyModelTextures, mergeModelByMaterial, parseEmbeddedGltf } from '../src/gltf-loader.js';

const MB = 1024 * 1024;
const PHONE = renderCaps(detectDevice({ userAgent: 'iPhone', maxTouchPoints: 5, devicePixelRatio: 3 }));

// n 512 px images, the size a phone uploads; 17 of them are about 22 MB with mipmaps.
const imagesOf = (n) => Array.from({ length: n }, () => ({ width: 512, height: 512 }));
const bytesOf = (n, caps = PHONE) => estimatePieceTextureBytes(imagesOf(n), caps.maxTextureDim);

// A fake GPU: counts what is resident and fails the test the moment the budget is crossed.
function fakeGpu(caps, imageCount) {
  const bytesPerPiece = bytesOf(imageCount, caps);
  let breach = null;
  const gpu = { textureBytes: 0, peakBytes: 0, models: 0, peakModels: 0, loads: 0, uploads: 0, releases: 0, disposals: 0 };
  const ops = {
    async loadModel(url) {
      await Promise.resolve();
      gpu.loads += 1;
      gpu.models += 1;
      gpu.peakModels = Math.max(gpu.peakModels, gpu.models);
      const model = new THREE.Group();
      model.add(new THREE.Mesh(new THREE.BoxGeometry(20, 10, 12), new THREE.MeshBasicMaterial()));
      model.userData.url = url;
      model.userData.live = 0;
      return model;
    },
    textureImages: () => imagesOf(imageCount),
    async applyTextures(model) {
      await Promise.resolve();
      gpu.uploads += 1;
      model.userData.live = bytesPerPiece;
      gpu.textureBytes += bytesPerPiece;
      gpu.peakBytes = Math.max(gpu.peakBytes, gpu.textureBytes);
      if (gpu.textureBytes > caps.textureBudgetBytes) breach = gpu.textureBytes;
      return { textures: 3, bytes: bytesPerPiece };
    },
    releaseTextures(model) {
      if (model.userData.live > 0) gpu.releases += 1;
      gpu.textureBytes -= model.userData.live;
      model.userData.live = 0;
    },
    disposeModel(model) {
      ops.releaseTextures(model);
      gpu.models -= 1;
      gpu.disposals += 1;
    },
  };
  return { gpu, ops, bytesPerPiece, breach: () => breach };
}

function ring(streamer, count, radius = 230) {
  const scene = new THREE.Group();
  for (let i = 0; i < count; i++) {
    const a = (i / count) * Math.PI * 2;
    const holder = new THREE.Group();
    holder.position.set(Math.sin(a) * radius, 0, Math.cos(a) * radius);
    scene.add(holder);
    streamer.add({ id: `m${i}`, url: `parts/m${i}/part.gltf`, holder, center: [holder.position.x, 0, holder.position.z], radius: 14, proxySize: [24, 12, 14] });
  }
  return scene;
}

function viewAt(angle, radius = 230) {
  const eye = [Math.sin(angle) * (radius - 15), 14, Math.cos(angle) * (radius - 15)];
  const ahead = angle + 0.19;
  const focus = [Math.sin(ahead) * radius, 4, Math.cos(ahead) * radius];
  const f = [focus[0] - eye[0], focus[1] - eye[1], focus[2] - eye[2]];
  const len = Math.hypot(...f);
  return { eye, focus, forward: f.map((v) => v / len), halfFovRad: 0.6 };
}

for (const count of [30, 60, 200]) {
  test(`${count} pieces of 22 MB each stay inside a phone budget through a full fly-around`, async () => {
    const { gpu, ops, bytesPerPiece: perPiece, breach } = fakeGpu(PHONE, 17);
    assert.ok(perPiece > 22 * MB && perPiece < 23 * MB);
    const tiers = [];
    const streamer = createPieceStreamer({ caps: PHONE, ops, defaultTextureBytes: perPiece, onTier: (id, tier) => tiers.push([id, tier]) });
    ring(streamer, count);

    for (let step = 0; step <= 48; step++) {
      const angle = (step / 48) * Math.PI * 2;
      streamer.update(viewAt(angle), { force: true });
      await streamer.settle();
      const s = streamer.stats();
      assert.equal(s.full + s.flat + s.proxy, count, 'every piece is always represented');
      assert.ok(s.textureBytes <= PHONE.textureBudgetBytes);
      assert.equal(s.textureBytes, gpu.textureBytes, 'bookkeeping matches what is on the GPU');
      assert.ok(s.full <= PHONE.maxTexturedPieces);
      assert.ok(s.full + s.flat <= PHONE.maxLivePieces);
      assert.equal(gpu.models, s.full + s.flat);
      assert.ok(s.full >= 1, 'what the camera looks at is textured');
      // the piece right ahead of the camera is in full
      const aheadIdx = Math.round((((angle + 0.19) % (Math.PI * 2)) / (Math.PI * 2)) * count) % count;
      assert.equal(streamer.tierOf(`m${aheadIdx}`), 'full', `step ${step}: m${aheadIdx} should be textured`);
    }
    assert.equal(breach(), null, 'the budget was never crossed, not even between frames');
    assert.ok(gpu.peakBytes <= PHONE.textureBudgetBytes, `peak ${gpu.peakBytes / MB} MB`);
    assert.equal(gpu.peakBytes, Math.floor(PHONE.textureBudgetBytes / perPiece) * perPiece);
    assert.ok(gpu.peakModels <= PHONE.maxLivePieces);
    assert.ok(count * perPiece > 400 * MB, 'unbounded, this manifest would be past the Safari tab limit');
    if (count > PHONE.maxLivePieces) {
      assert.ok(gpu.releases > 0 && gpu.disposals > 0, 'pieces left behind were really released');
    }

    streamer.dispose();
    assert.equal(gpu.textureBytes, 0);
    assert.equal(gpu.models, 0);
  });
}

test('pinning a far piece loads it in full and evicts something else instead', async () => {
  const { gpu, ops, bytesPerPiece: perPiece } = fakeGpu(PHONE, 17);
  const streamer = createPieceStreamer({ caps: PHONE, ops, defaultTextureBytes: perPiece });
  ring(streamer, 60);
  streamer.update(viewAt(0), { force: true });
  await streamer.settle();
  assert.equal(streamer.tierOf('m30'), 'proxy', 'the far side starts as placeholders');
  streamer.setPinned(['m30']);
  streamer.update(viewAt(0));
  await streamer.settle();
  assert.equal(streamer.tierOf('m30'), 'full');
  assert.ok(gpu.textureBytes <= PHONE.textureBudgetBytes);
});

test('placeholders stand in for evicted pieces and take the real size after a first load', async () => {
  const { ops } = fakeGpu(PHONE, 7);
  const streamer = createPieceStreamer({ caps: PHONE, ops, defaultTextureBytes: 10 * MB });
  const scene = ring(streamer, 40);
  streamer.update(viewAt(0), { force: true });
  await streamer.settle();
  for (const holder of scene.children) {
    const visible = holder.children.filter((c) => c.visible);
    assert.equal(visible.length, 1, 'exactly one representation per piece');
  }
  const near = scene.children[0];
  const proxy = near.children.find((c) => c.userData.kind === 'proxy');
  assert.equal(proxy.visible, false);
  assert.ok(Math.abs(proxy.scale.x - 20 * 0.94) < 1e-6, 'placeholder resized to the loaded model');
  const far = scene.children[20];
  assert.equal(far.children.length, 1);
  assert.equal(far.children[0].userData.kind, 'proxy');
});

test('a piece that fails to load keeps its placeholder and does not block the rest', async () => {
  const { ops } = fakeGpu(PHONE, 4);
  const load = ops.loadModel;
  ops.loadModel = async (url) => { if (url.includes('m1/')) throw new Error('HTTP 404'); return load(url); };
  const err = console.error;
  console.error = () => {};
  try {
    const streamer = createPieceStreamer({ caps: PHONE, ops, defaultTextureBytes: 5 * MB });
    ring(streamer, 4);
    streamer.update(viewAt(0), { force: true });
    await streamer.settle();
    assert.equal(streamer.tierOf('m1'), 'proxy');
    assert.equal(streamer.tierOf('m0'), 'full');
    assert.equal(streamer.tierOf('m2'), 'full');
    assert.equal(streamer.stats().failed, 1);
  } finally {
    console.error = err;
  }
});

test('desktop keeps a 30-piece world fully textured', async () => {
  const caps = renderCaps(detectDevice({ userAgent: 'Macintosh', devicePixelRatio: 2 }));
  const { gpu, ops, bytesPerPiece } = fakeGpu(caps, 8);
  const streamer = createPieceStreamer({ caps, ops, defaultTextureBytes: 12 * MB });
  ring(streamer, 30);
  streamer.update(viewAt(0), { force: true });
  await streamer.settle();
  assert.equal(streamer.stats().full, 30);
  assert.equal(gpu.textureBytes, 30 * bytesPerPiece);
  assert.ok(gpu.textureBytes <= caps.textureBudgetBytes);
});

// A real piece: one textured triangle per node, parsed and merged by the shipping loader.
function realPieceText() {
  const header = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(header, 0);
  header.writeUInt32BE(13, 8);
  header.write('IHDR', 12, 'latin1');
  header.writeUInt32BE(1024, 16);
  header.writeUInt32BE(1024, 20);
  const chunks = [
    Buffer.from(new Float32Array([0, 0, 0, 4, 0, 0, 0, 6, 0]).buffer),
    Buffer.from(new Float32Array([0, 0, 1, 0, 0, 1]).buffer),
    header,
  ];
  const bufferViews = [];
  let off = 0;
  for (const c of chunks) { bufferViews.push({ buffer: 0, byteOffset: off, byteLength: c.length }); off += c.length; }
  const bin = Buffer.concat(chunks);
  return JSON.stringify({
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ children: [1, 2] }, { mesh: 0 }, { mesh: 1, translation: [6, 0, 0] }],
    meshes: [
      { primitives: [{ attributes: { POSITION: 0, TEXCOORD_0: 1 }, material: 0 }] },
      { primitives: [{ attributes: { POSITION: 0, TEXCOORD_0: 1 }, material: 1 }] },
    ],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [0, 0, 0], max: [4, 6, 0] },
      { bufferView: 1, componentType: 5126, count: 3, type: 'VEC2' },
    ],
    bufferViews,
    buffers: [{ byteLength: bin.length, uri: `data:application/octet-stream;base64,${bin.toString('base64')}` }],
    images: [{ bufferView: 2, mimeType: 'image/png' }],
    textures: [{ source: 0 }],
    materials: [
      { name: 'Hull', pbrMetallicRoughness: { baseColorTexture: { index: 0 } }, normalTexture: { index: 0 } },
      { name: 'Coat', pbrMetallicRoughness: { baseColorTexture: { index: 0 } }, extensions: { KHR_materials_clearcoat: { clearcoatFactor: 0.4 } } },
    ],
  });
}

test('geometries, materials and textures return to the baseline after flying around twice', async () => {
  const text = realPieceText();
  const live = { geometries: new Set(), materials: new Set(), textures: new Set() };
  const track = (kind, obj) => {
    if (!obj || live[kind].has(obj)) return;
    live[kind].add(obj);
    obj.addEventListener('dispose', () => live[kind].delete(obj));
  };
  const watch = (model) => model.traverse((o) => {
    if (!o.isMesh) return;
    track('geometries', o.geometry);
    track('materials', o.material);
    for (const k of ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap', 'clearcoatMap']) track('textures', o.material[k]);
  });
  const ops = {
    async loadModel() {
      await Promise.resolve();
      const model = mergeModelByMaterial(parseEmbeddedGltf(text));
      watch(model);
      return model;
    },
    async applyTextures(model, opts) {
      const res = await applyModelTextures(model, { ...opts, decode: async (image, target) => ({ width: target.width, height: target.height }) });
      watch(model);
      return res;
    },
  };
  const count = 40;
  const streamer = createPieceStreamer({ caps: PHONE, ops });
  ring(streamer, count);
  const sizes = () => ({ geometries: live.geometries.size, materials: live.materials.size, textures: live.textures.size });

  streamer.update(viewAt(0), { force: true });
  await streamer.settle();
  const baseline = sizes();
  assert.ok(baseline.geometries > 0 && baseline.textures > 0);
  for (let lap = 0; lap < 2; lap++) {
    for (let step = 1; step <= 24; step++) {
      streamer.update(viewAt((step / 24) * Math.PI * 2), { force: true });
      await streamer.settle();
      const s = streamer.stats();
      assert.equal(live.geometries.size, (s.full + s.flat) * 2, 'two merged meshes per loaded piece, none left over');
    }
  }
  assert.deepEqual(sizes(), baseline, 'back where it started, holding exactly what it held');
  streamer.dispose();
  assert.deepEqual(sizes(), { geometries: 0, materials: 0, textures: 0 }, 'dispose frees everything');
});
