import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from '../vendor/three.mjs';
import {
  detectDevice,
  estimatePieceTextureBytes,
  fitTextureSize,
  planResidency,
  renderCaps,
  summarizePlan,
  textureBytes,
  unboundedTextureBytes,
  viewPriority,
} from '../src/gpu-budget.js';
import {
  applyModelTextures,
  disposeModel,
  mergeModelByMaterial,
  modelTextureBytes,
  modelTextureImages,
  parseEmbeddedGltf,
  readImageSize,
  releaseModelTextures,
} from '../src/gltf-loader.js';

import { setTextureClass } from '../src/gltf-loader.js';

// A build without a texture class gets a stand-in with the same surface.
if (!('CanvasTexture' in THREE)) {
  setTextureClass(class {
    constructor(image) { this.image = image; this.offset = new THREE.Vector2(); this.repeat = new THREE.Vector2(1, 1); this.rotation = 0; this.userData = {}; }
    addEventListener(type, fn) { (this.listeners ??= []).push([type, fn]); }
    dispose() { for (const [type, fn] of this.listeners ?? []) if (type === 'dispose') fn({ type, target: this }); }
  });
}

const MB = 1024 * 1024;
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1';
const DESKTOP = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36';

test('texture memory arithmetic: RGBA8 plus a one-third mip chain', () => {
  assert.equal(textureBytes(2048, 2048, { mipmaps: false }), 16 * MB);
  assert.equal(textureBytes(2048, 2048), Math.ceil((16 * MB * 4) / 3));
  assert.equal(textureBytes(0, 512), 0);
  assert.deepEqual(fitTextureSize(2048, 1024, 512), { width: 512, height: 256, scaled: true });
  assert.deepEqual(fitTextureSize(384, 384, 512), { width: 384, height: 384, scaled: false });
  assert.equal(estimatePieceTextureBytes([{ width: 2048, height: 2048 }, { width: 256, height: 256 }], 512),
    textureBytes(512, 512) + textureBytes(256, 256));
});

test('device classes: desktop keeps its look, phones get tighter caps', () => {
  const desktop = renderCaps(detectDevice({ userAgent: DESKTOP, devicePixelRatio: 2, hardwareConcurrency: 8 }));
  assert.equal(desktop.tier, 'desktop');
  assert.equal(desktop.pixelRatio, 2);
  assert.equal(desktop.shadowMapSize, 2048);
  assert.equal(renderCaps(detectDevice({ userAgent: DESKTOP, devicePixelRatio: 3 })).pixelRatio, 2);

  const phone = renderCaps(detectDevice({ userAgent: IPHONE, maxTouchPoints: 5, devicePixelRatio: 3 }));
  assert.equal(phone.tier, 'mobile');
  assert.equal(phone.pixelRatio, 1.5);
  assert.equal(phone.shadowMapSize, 1024);
  assert.ok(phone.maxTextureDim <= 512);
  assert.ok(phone.textureBudgetBytes <= 128 * MB, 'phone texture budget stays far below the Safari tab limit');

  const ipad = detectDevice({ userAgent: DESKTOP.replace('Chrome/130.0 ', ''), maxTouchPoints: 5, devicePixelRatio: 2 });
  assert.equal(ipad.mobile, true, 'iPadOS reports a Macintosh user agent with touch points');

  const low = renderCaps(detectDevice({ userAgent: 'Mozilla/5.0 (Linux; Android 12) Mobile', devicePixelRatio: 2.6, deviceMemory: 2 }));
  assert.equal(low.tier, 'mobile-low');
  assert.equal(low.softShadows, false);
  assert.equal(low.shadowMapSize, 512);
  assert.ok(low.textureBudgetBytes < phone.textureBudgetBytes);
  assert.equal(renderCaps(detectDevice({ userAgent: IPHONE, devicePixelRatio: 1 })).pixelRatio, 1);
});

test('view priority favours what the camera is heading for and what it looks at', () => {
  const view = { eye: [0, 0, 0], forward: [0, 0, -1], halfFovRad: Math.PI / 6 };
  const ahead = viewPriority(view, [0, 0, -50]);
  const behind = viewPriority(view, [0, 0, 50]);
  assert.ok(ahead < behind, 'same distance, but the one behind the camera ranks lower');
  assert.ok(viewPriority(view, [0, 0, -20]) < ahead);
  const withFocus = { ...view, focus: [0, 0, 400] };
  assert.ok(viewPriority(withFocus, [0, 0, 395]) < viewPriority(withFocus, [0, 0, -50]), 'a preset target pulls its pieces in');
  assert.equal(viewPriority(view, [0, 0, -10], 30), 0, 'inside the piece radius');
});

test('residency plan never exceeds the texture budget or the piece caps', () => {
  const caps = { textureBudgetBytes: 96 * MB, maxTexturedPieces: 12, maxLivePieces: 24 };
  for (const count of [1, 5, 30, 60, 500]) {
    const pieces = Array.from({ length: count }, (_, i) => ({ id: `p${i}`, priority: i * 10, textureBytes: 22 * MB }));
    const plan = planResidency(pieces, caps);
    const sum = summarizePlan(pieces, plan);
    assert.equal(sum.full + sum.flat + sum.proxy, count);
    assert.ok(sum.textureBytes <= caps.textureBudgetBytes, `${count} pieces: ${sum.textureBytes} over budget`);
    assert.ok(sum.full <= caps.maxTexturedPieces);
    assert.ok(sum.full + sum.flat <= caps.maxLivePieces);
    assert.equal(plan.get('p0'), 'full', 'the nearest piece is always shown in full');
  }
  const pieces = Array.from({ length: 60 }, (_, i) => ({ id: `p${i}`, priority: i, textureBytes: 22 * MB }));
  assert.equal(summarizePlan(pieces, planResidency(pieces, caps)).full, 4, '96 MB holds four 22 MB pieces');
  assert.ok(unboundedTextureBytes(60, 22 * MB) > 1024 * MB, 'the same 60 pieces unbounded would need over a gigabyte');
});

test('pinned pieces win, a single oversized piece still shows, and residents are sticky', () => {
  const caps = { textureBudgetBytes: 40 * MB, maxTexturedPieces: 4, maxLivePieces: 6 };
  const pieces = [
    { id: 'near', priority: 1, textureBytes: 30 * MB },
    { id: 'mid', priority: 5, textureBytes: 30 * MB },
    { id: 'far', priority: 900, textureBytes: 30 * MB, pinned: true },
  ];
  const plan = planResidency(pieces, caps);
  assert.equal(plan.get('far'), 'full');
  assert.equal(plan.get('near'), 'flat');

  const huge = planResidency([{ id: 'only', priority: 3, textureBytes: 500 * MB }], caps);
  assert.equal(huge.get('only'), 'full');

  const a = { id: 'a', priority: 100, textureBytes: 30 * MB, tier: 'full' };
  const b = { id: 'b', priority: 95, textureBytes: 30 * MB, tier: 'flat' };
  assert.equal(planResidency([a, b], caps).get('a'), 'full', 'a slightly nearer newcomer does not evict a resident');
  assert.equal(planResidency([a, { ...b, priority: 40 }], caps).get('b'), 'full', 'a clearly nearer one does');
});

// A one-triangle glTF with two materials sharing three embedded images.
function texturedDoc() {
  const png = (w, h) => {
    const b = Buffer.alloc(33);
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b, 0);
    b.writeUInt32BE(13, 8);
    b.write('IHDR', 12, 'latin1');
    b.writeUInt32BE(w, 16);
    b.writeUInt32BE(h, 20);
    return b;
  };
  const pos = Buffer.from(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]).buffer);
  const uv = Buffer.from(new Float32Array([0, 0, 1, 0, 0, 1]).buffer);
  const imgs = [png(2048, 2048), png(1024, 512), png(256, 256)];
  const chunks = [pos, uv, ...imgs];
  const views = [];
  let off = 0;
  for (const c of chunks) { views.push({ buffer: 0, byteOffset: off, byteLength: c.length }); off += c.length; }
  const bin = Buffer.concat(chunks);
  return {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, TEXCOORD_0: 1 }, material: 0 }, { attributes: { POSITION: 0, TEXCOORD_0: 1 }, material: 1 }] }],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [0, 0, 0], max: [1, 1, 0] },
      { bufferView: 1, componentType: 5126, count: 3, type: 'VEC2' },
    ],
    bufferViews: views,
    buffers: [{ byteLength: bin.length, uri: `data:application/octet-stream;base64,${bin.toString('base64')}` }],
    images: imgs.map((_, i) => ({ bufferView: 2 + i, mimeType: 'image/png' })),
    samplers: [{ wrapS: 33071 }],
    textures: [{ source: 0, sampler: 0 }, { source: 1 }, { source: 2 }],
    materials: [
      { name: 'Hull', pbrMetallicRoughness: { baseColorTexture: { index: 0 }, metallicRoughnessTexture: { index: 1 } }, normalTexture: { index: 2, scale: 0.5 } },
      { name: 'Trim', pbrMetallicRoughness: { baseColorFactor: [0.2, 0.4, 0.6, 1], baseColorTexture: { index: 0 }, roughnessFactor: 0.3 } },
    ],
  };
}

test('image headers are measured without decoding', () => {
  const root = parseEmbeddedGltf(texturedDoc());
  assert.deepEqual(modelTextureImages(root), [
    { width: 2048, height: 2048 },
    { width: 1024, height: 512 },
    { width: 256, height: 256 },
  ]);
  assert.equal(readImageSize(new Uint8Array(40)), null);
  const jpeg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x04, 0x00, 0x00, 0xff, 0xc0, 0x00, 0x11, 0x08, 0x03, 0x00, 0x02, 0x00, 0x03, 0x01, 0x22, 0x00, 0x02, 0x11, 0x01, 0x03, 0x11, 0x01]);
  assert.deepEqual(readImageSize(jpeg), { width: 512, height: 768 });
});

test('textures attach with the device cap, release fully, and can be attached again', async () => {
  const root = parseEmbeddedGltf(texturedDoc());
  const mats = [];
  root.traverse((o) => { if (o.isMesh) mats.push(o.material); });
  const [hull, trim] = mats;
  const flatColor = hull.color.clone();
  assert.equal(hull.map, null, 'geometry loads untextured');

  const decoded = [];
  const closed = [];
  const decode = async (image, target) => {
    decoded.push([image.width, image.height, target.width, target.height]);
    const d = { width: target.width, height: target.height, close() { closed.push(d); } };
    return d;
  };
  const res = await applyModelTextures(root, { maxDim: 512, anisotropy: 2, decode });
  assert.equal(decoded.length, 3, 'each image is decoded once even when two materials share it');
  assert.deepEqual(decoded[0], [2048, 2048, 512, 512]);
  assert.deepEqual(decoded[1], [1024, 512, 512, 256]);
  assert.equal(res.textures, 3);
  assert.equal(res.bytes, textureBytes(512, 512) + textureBytes(512, 256) + textureBytes(256, 256));
  assert.equal(modelTextureBytes(root), res.bytes);
  assert.ok(res.bytes < estimatePieceTextureBytes(modelTextureImages(root), 4096) / 10, 'the cap cuts this piece by more than 10x');

  assert.ok(hull.map && hull.map === trim.map, 'shared image, shared texture');
  assert.equal(hull.map.flipY, false);
  assert.equal(hull.map.colorSpace, THREE.SRGBColorSpace);
  assert.equal(hull.map.wrapS, 1001);
  assert.equal(hull.map.anisotropy, 2);
  assert.equal(hull.roughnessMap, hull.metalnessMap);
  assert.notEqual(hull.roughnessMap.colorSpace, THREE.SRGBColorSpace);
  assert.equal(hull.roughness, 1, 'texture present: glTF default factor applies');
  assert.equal(hull.normalScale.x, 0.5);
  assert.equal(hull.normalScale.y, -0.5);
  assert.equal(hull.color.r, 1, 'no base colour factor means the texture is not tinted');
  assert.ok(Math.abs(trim.color.b - 0.6) < 1e-6);
  assert.equal(trim.roughness, 0.3);

  const live = [hull.map, hull.roughnessMap, hull.normalMap];
  let disposedEvents = 0;
  for (const t of live) t.addEventListener('dispose', () => { disposedEvents += 1; });
  assert.equal(releaseModelTextures(root), 3);
  assert.equal(disposedEvents, 3, 'every map is disposed');
  assert.equal(closed.length, 3, 'decoded bitmaps are closed');
  for (const m of mats) for (const k of ['map', 'roughnessMap', 'metalnessMap', 'normalMap', 'aoMap', 'emissiveMap']) assert.equal(m[k], null);
  assert.ok(hull.color.equals(flatColor), 'untextured look restored');
  assert.equal(modelTextureBytes(root), 0);

  const again = await applyModelTextures(root, { maxDim: 256, decode });
  assert.equal(again.bytes, textureBytes(256, 256) * 2 + textureBytes(256, 128));

  let geoDisposed = 0;
  root.traverse((o) => { if (o.isMesh) o.geometry.addEventListener('dispose', () => { geoDisposed += 1; }); });
  disposeModel(root);
  assert.equal(geoDisposed, 2);
  assert.equal(modelTextureBytes(root), 0);
});

test('a release during decoding discards the half-built textures', async () => {
  const root = parseEmbeddedGltf(texturedDoc());
  let closed = 0;
  let release;
  const gate = new Promise((r) => { release = r; });
  const decode = async (image, target) => { await gate; return { width: target.width, height: target.height, close() { closed += 1; } }; };
  const pending = applyModelTextures(root, { maxDim: 512, decode });
  releaseModelTextures(root);
  release();
  const res = await pending;
  assert.equal(res.stale, true);
  assert.equal(res.bytes, 0);
  assert.equal(modelTextureBytes(root), 0);
  assert.ok(closed >= 1);
  root.traverse((o) => { if (o.isMesh) assert.equal(o.material.map, null); });
});

test('a failed image is skipped without losing the rest', async () => {
  const root = parseEmbeddedGltf(texturedDoc());
  const warn = console.warn;
  console.warn = () => {};
  try {
    const decode = async (image, target) => {
      if (image.width === 256) throw new Error('bad image');
      return { width: target.width, height: target.height };
    };
    const res = await applyModelTextures(root, { maxDim: 512, decode });
    assert.equal(res.textures, 2);
  } finally {
    console.warn = warn;
  }
});

test('merging by material keeps every triangle where it was and cuts the mesh count', async () => {
  const root = new THREE.Group();
  const matA = new THREE.MeshStandardMaterial();
  const matB = new THREE.MeshStandardMaterial();
  const tri = (indexed) => {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]), 3));
    g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 0, 1, 0, 0, 1]), 3));
    if (indexed) g.setIndex(new THREE.BufferAttribute(new Uint16Array([0, 1, 2]), 1));
    return g;
  };
  const place = (mat, x, sx, indexed) => {
    const node = new THREE.Group();
    node.position.set(x, 2, 0);
    node.scale.set(sx, 1, 1);
    node.add(new THREE.Mesh(tri(indexed), mat));
    root.add(node);
  };
  place(matA, 0, 1, true);
  place(matA, 10, 2, false);
  place(matA, 20, -1, true);
  place(matB, 30, 1, true);
  place(matB, 40, 1, true);
  root.position.set(100, 0, 0);

  const before = new THREE.Box3().setFromObject(root);
  mergeModelByMaterial(root);
  const meshes = [];
  root.traverse((o) => { if (o.isMesh) meshes.push(o); });
  assert.equal(meshes.length, 2, 'five meshes, two materials');
  assert.equal(root.children.length, 2, 'the empty node tree is gone');
  const a = meshes.find((x) => x.material === matA);
  assert.equal(a.geometry.index.count, 9);
  assert.equal(a.geometry.getAttribute('position').count, 9);
  const after = new THREE.Box3().setFromObject(root);
  assert.ok(before.min.distanceTo(after.min) < 1e-5 && before.max.distanceTo(after.max) < 1e-5, 'same bounds in the world');

  // the mirrored triangle keeps facing +Z: winding is reversed along with the scale
  const pos = a.geometry.getAttribute('position');
  const idx = a.geometry.index;
  for (let t = 0; t < 3; t++) {
    const p = [0, 1, 2].map((k) => new THREE.Vector3().fromBufferAttribute(pos, idx.getX(t * 3 + k)));
    const n = new THREE.Vector3().crossVectors(p[1].clone().sub(p[0]), p[2].clone().sub(p[0]));
    assert.ok(n.z > 0, `triangle ${t} faces forward`);
    assert.ok(Math.abs(a.geometry.getAttribute('normal').getZ(idx.getX(t * 3)) - 1) < 1e-6);
  }

  const single = new THREE.Group();
  single.add(new THREE.Mesh(tri(true), matA));
  const child = single.children[0];
  mergeModelByMaterial(single);
  assert.equal(single.children[0], child, 'nothing to merge leaves the model untouched');
});
