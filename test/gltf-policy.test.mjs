import test from 'node:test';
import assert from 'node:assert/strict';
import {
  GLTF_LIMITS,
  GltfPolicyError,
  base64DecodedLength,
  checkImageSize,
  checkResourceUri,
  parseAndCheckGltfText,
  readGlbChunks,
  sniffImageSize,
  validateGltfDocument,
} from '../src/gltf-policy.js';

const BASE = 'https://example.github.io/project/parts/p001/part.gltf';

function b64(bytes) {
  return Buffer.from(bytes).toString('base64');
}

function pngHeader(width, height) {
  const b = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(b, 0);
  b.writeUInt32BE(13, 8);
  b.write('IHDR', 12, 'latin1');
  b.writeUInt32BE(width, 16);
  b.writeUInt32BE(height, 20);
  b[24] = 8;
  b[25] = 2;
  return b;
}

function jpegHeader(width, height) {
  const app0 = Buffer.from([0xff, 0xe0, 0x00, 0x10, 0x4a, 0x46, 0x49, 0x46, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0]);
  const sof = Buffer.from([0xff, 0xc0, 0x00, 0x11, 0x08, height >> 8, height & 255, width >> 8, width & 255, 3, 1, 0x22, 0, 2, 0x11, 1, 3, 0x11, 1]);
  return Buffer.concat([Buffer.from([0xff, 0xd8]), app0, sof]);
}

function minimalDoc(extra = {}) {
  const bin = Buffer.alloc(36);
  return {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: 'VEC3' }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36 }],
    buffers: [{ byteLength: 36, uri: `data:application/octet-stream;base64,${b64(bin)}` }],
    ...extra,
  };
}

test('uri policy allows embedded base64 data of known media types', () => {
  assert.equal(checkResourceUri('data:application/octet-stream;base64,AAAA').ok, true);
  assert.equal(checkResourceUri('data:image/png;base64,AAAA').kind, 'data');
  assert.equal(checkResourceUri('data:image/jpeg;base64,AAAA').ok, true);
  assert.equal(checkResourceUri('DATA:image/webp;base64,AAAA').ok, true);
});

test('uri policy refuses data uris that are not plain base64 media', () => {
  for (const uri of [
    'data:text/html;base64,PHNjcmlwdD4=',
    'data:image/svg+xml;base64,PHN2Zz4=',
    'data:image/png,rawbytes',
    'data:application/javascript;base64,AAAA',
    'data:image/png;base64',
  ]) {
    assert.equal(checkResourceUri(uri).ok, false, uri);
  }
});

test('uri policy allows relative paths that stay inside the piece directory', () => {
  const a = checkResourceUri('textures/wall.png', { baseUrl: BASE });
  assert.equal(a.ok, true);
  assert.equal(a.url, 'https://example.github.io/project/parts/p001/textures/wall.png');
  assert.equal(checkResourceUri('part.bin', { baseUrl: BASE }).ok, true);
  assert.equal(checkResourceUri('./part.bin', { baseUrl: BASE }).ok, true);
  assert.equal(checkResourceUri('part%20one.bin', { baseUrl: BASE }).ok, true);
  assert.equal(checkResourceUri('part.bin').ok, true, 'no base url: still a plain relative path');
});

test('uri policy refuses every way of leaving the project', () => {
  const refused = [
    'http://evil.example/x.bin',
    'https://evil.example/x.png',
    'HTTPS://evil.example/x.png',
    '//evil.example/x.png',
    '/etc/passwd',
    '/project/other/x.bin',
    '../p002/part.bin',
    'textures/../../secret.bin',
    '..',
    '%2e%2e/secret.bin',
    '%2E%2E%2Fsecret.bin',
    '%252e%252e/secret.bin',
    'textures/..%2f..%2fsecret.bin',
    '..\\secret.bin',
    '\\\\evil.example\\share\\x.bin',
    'textures\\wall.png',
    'blob:https://example.github.io/1234',
    'file:///etc/passwd',
    'javascript:alert(1)',
    'ftp://evil.example/x.bin',
    'ws://evil.example/',
    'x.bin?cache=1',
    'x.bin#frag',
    ' http://evil.example/x.bin',
    'ht\ttp://evil.example/x.bin',
    'x\u0000.bin',
    '%00.bin',
    '',
  ];
  for (const uri of refused) {
    const verdict = checkResourceUri(uri, { baseUrl: BASE });
    assert.equal(verdict.ok, false, `should refuse ${JSON.stringify(uri)}`);
    assert.equal(typeof verdict.reason, 'string');
  }
  assert.equal(checkResourceUri(undefined).ok, false);
  assert.equal(checkResourceUri(42).ok, false);
});

test('uri policy honours an explicit project root', () => {
  const root = '/project/parts/';
  assert.equal(checkResourceUri('shared/a.png', { baseUrl: BASE, projectRoot: root }).ok, true);
  const tight = checkResourceUri('a.png', { baseUrl: BASE, projectRoot: '/project/parts/p002/' });
  assert.equal(tight.ok, false);
});

test('base64 length is computed without decoding', () => {
  assert.equal(base64DecodedLength(''), 0);
  assert.equal(base64DecodedLength(b64([1])), 1);
  assert.equal(base64DecodedLength(b64([1, 2])), 2);
  assert.equal(base64DecodedLength(b64([1, 2, 3])), 3);
  assert.equal(base64DecodedLength(b64(Buffer.alloc(1000))), 1000);
});

test('image headers are read without decoding the picture', () => {
  assert.deepEqual(sniffImageSize(pngHeader(512, 256)), { type: 'png', width: 512, height: 256 });
  assert.deepEqual(sniffImageSize(jpegHeader(2048, 1024)), { type: 'jpeg', width: 2048, height: 1024 });
  assert.equal(sniffImageSize(Buffer.from('not an image at all, just text')), null);
  assert.equal(sniffImageSize(Buffer.alloc(4)), null);
});

test('image bomb guard refuses oversized or unreadable images', () => {
  assert.equal(checkImageSize({ width: 2048, height: 2048 }).ok, true);
  assert.equal(checkImageSize({ width: 4096, height: 4096 }).ok, true);
  assert.equal(checkImageSize({ width: 4097, height: 16 }).ok, false);
  assert.equal(checkImageSize({ width: 16, height: 30000 }).ok, false);
  assert.equal(checkImageSize({ width: 0, height: 10 }).ok, false);
  assert.equal(checkImageSize(null).ok, false);
  assert.equal(checkImageSize({ width: 3000, height: 3000 }, { ...GLTF_LIMITS, maxImagePixels: 1_000_000 }).ok, false);
});

test('a well-formed embedded document passes', () => {
  const verdict = validateGltfDocument(minimalDoc(), { baseUrl: BASE });
  assert.deepEqual(verdict.errors, []);
  assert.equal(verdict.ok, true);
  assert.equal(verdict.stats.bufferBytes, 36);
  assert.equal(verdict.stats.primitives, 1);
});

test('documents that reference outside resources are refused', () => {
  const buf = validateGltfDocument(minimalDoc({ buffers: [{ byteLength: 36, uri: 'https://evil.example/a.bin' }] }), { baseUrl: BASE });
  assert.equal(buf.ok, false);
  assert.match(buf.errors.join('\n'), /buffers\[0\]\.uri refused/);

  for (const uri of ['https://tracker.example/pixel.png', '//tracker.example/p.png', '../../index.html', 'javascript:alert(1)', 'blob:x', 'file:///x.png']) {
    const img = validateGltfDocument(minimalDoc({ images: [{ uri }] }), { baseUrl: BASE });
    assert.equal(img.ok, false, uri);
    assert.match(img.errors.join('\n'), /images\[0\]\.uri refused/);
  }
  const notImage = validateGltfDocument(minimalDoc({ images: [{ uri: 'data:application/octet-stream;base64,AAAA' }] }));
  assert.equal(notImage.ok, false);
});

test('count and size caps are enforced', () => {
  const limits = { ...GLTF_LIMITS, maxAccessors: 2, maxTextures: 1, maxImages: 1, maxMeshes: 1, maxPrimitives: 1, maxBufferBytes: 32, maxAccessorCount: 2 };
  const doc = minimalDoc({
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3' },
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3' },
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3' },
    ],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }, { attributes: { POSITION: 1 } }] }, { primitives: [] }],
    textures: [{ source: 0 }, { source: 0 }],
    images: [{ bufferView: 0 }, { bufferView: 0 }],
  });
  const verdict = validateGltfDocument(doc, { limits });
  const text = verdict.errors.join('\n');
  assert.equal(verdict.ok, false);
  assert.match(text, /accessors has 3 entries, maximum is 2/);
  assert.match(text, /meshes has 2 entries, maximum is 1/);
  assert.match(text, /textures has 2 entries, maximum is 1/);
  assert.match(text, /images has 2 entries, maximum is 1/);
  assert.match(text, /primitives, maximum is 1/);
  assert.match(text, /buffers total 36 bytes, maximum is 32/);
  assert.match(text, /accessors\[0\]\.count must be 0\.\.2/);
});

test('buffers that lie about their length are refused', () => {
  const short = minimalDoc();
  short.buffers[0].byteLength = 4096;
  short.bufferViews[0].byteLength = 4096;
  assert.equal(validateGltfDocument(short).ok, false);

  const overrun = minimalDoc();
  overrun.bufferViews[0].byteLength = 4000;
  assert.match(validateGltfDocument(overrun).errors.join('\n'), /runs past the end/);

  const badRef = minimalDoc();
  badRef.accessors[0].bufferView = 9;
  assert.match(validateGltfDocument(badRef).errors.join('\n'), /bufferView is out of range/);

  const negative = minimalDoc();
  negative.accessors[0].count = -1;
  assert.equal(validateGltfDocument(negative).ok, false);
});

test('malformed input fails with a policy error, never an uncaught crash', () => {
  for (const text of ['', '{', 'null', '[]', '"string"', '{"asset":{"version":"1.0"}}', '{"asset":{"version":"2.0"},"buffers":"nope"}', '{"asset":{"version":"2.0"},"images":[null]}', '{"asset":{"version":"2.0"},"buffers":[null]}']) {
    assert.throws(() => parseAndCheckGltfText(text), GltfPolicyError, JSON.stringify(text));
  }
  assert.throws(() => parseAndCheckGltfText(42), GltfPolicyError);
  assert.throws(() => parseAndCheckGltfText('x'.repeat(64), { limits: { ...GLTF_LIMITS, maxFileBytes: 32 } }), /larger than 32 bytes/);
});

test('embedded images are size-checked before decoding', () => {
  const png = pngHeader(1024, 1024);
  const ok = minimalDoc({ images: [{ uri: `data:image/png;base64,${b64(png)}` }] });
  const out = parseAndCheckGltfText(JSON.stringify(ok));
  assert.deepEqual(out.imageSizes, [{ index: 0, width: 1024, height: 1024 }]);

  const bomb = minimalDoc({ images: [{ uri: `data:image/png;base64,${b64(pngHeader(30000, 30000))}` }] });
  assert.throws(() => parseAndCheckGltfText(JSON.stringify(bomb)), /images\[0\] refused: image is 30000x30000/);

  const garbage = minimalDoc({ images: [{ uri: `data:image/png;base64,${b64(Buffer.alloc(64, 7))}` }] });
  assert.throws(() => parseAndCheckGltfText(JSON.stringify(garbage)), /not a recognised PNG, JPEG or WebP/);

  // Image stored in a bufferView of the embedded buffer.
  const jpg = jpegHeader(8192, 64);
  const bin = Buffer.concat([Buffer.alloc(36), jpg]);
  const viaView = minimalDoc({
    buffers: [{ byteLength: bin.length, uri: `data:application/octet-stream;base64,${b64(bin)}` }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36 }, { buffer: 0, byteOffset: 36, byteLength: jpg.length }],
    images: [{ bufferView: 1, mimeType: 'image/jpeg' }],
  });
  assert.throws(() => parseAndCheckGltfText(JSON.stringify(viaView)), /image is 8192x64/);
});

test('glb containers are bounds-checked', () => {
  const json = Buffer.from(JSON.stringify(minimalDoc({ buffers: [{ byteLength: 36 }] })));
  const jsonPad = Buffer.concat([json, Buffer.alloc((4 - (json.length % 4)) % 4, 0x20)]);
  const bin = Buffer.alloc(36);
  const header = Buffer.alloc(12);
  header.writeUInt32LE(0x46546c67, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(12 + 8 + jsonPad.length + 8 + bin.length, 8);
  const jh = Buffer.alloc(8);
  jh.writeUInt32LE(jsonPad.length, 0);
  jh.writeUInt32LE(0x4e4f534a, 4);
  const bh = Buffer.alloc(8);
  bh.writeUInt32LE(bin.length, 0);
  bh.writeUInt32LE(0x004e4942, 4);
  const glb = Buffer.concat([header, jh, jsonPad, bh, bin]);

  const chunks = readGlbChunks(glb);
  assert.equal(chunks.bin.byteLength, 36);
  const out = parseAndCheckGltfText(chunks.jsonText, { glbBin: chunks.bin });
  assert.equal(out.stats.bufferBytes, 36);

  assert.throws(() => readGlbChunks(Buffer.alloc(8)), GltfPolicyError);
  assert.throws(() => readGlbChunks(Buffer.alloc(64)), /Invalid GLB header/);
  const lying = Buffer.from(glb);
  lying.writeUInt32LE(0xfffffff0, 12);
  assert.throws(() => readGlbChunks(lying), /runs past the file/);
  const truncated = glb.subarray(0, glb.length - 20);
  assert.throws(() => readGlbChunks(truncated), GltfPolicyError);
  assert.throws(() => readGlbChunks(glb, { ...GLTF_LIMITS, maxFileBytes: 16 }), /too large/);
});

function geometryDoc({ accessors, bufferViews, primitives, nodes, byteLength = 72 } = {}) {
  const bin = Buffer.alloc(byteLength);
  return {
    asset: { version: '2.0' },
    buffers: [{ byteLength, uri: `data:application/octet-stream;base64,${b64(bin)}` }],
    bufferViews: bufferViews ?? [{ buffer: 0, byteOffset: 0, byteLength: 36 }, { buffer: 0, byteOffset: 36, byteLength: 6 }],
    accessors: accessors ?? [
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3' },
      { bufferView: 1, componentType: 5123, count: 3, type: 'SCALAR' },
    ],
    meshes: [{ primitives: primitives ?? [{ attributes: { POSITION: 0 }, indices: 1 }] }],
    nodes: nodes ?? [{ mesh: 0 }],
  };
}

test('a small indexed triangle passes the accessor checks', () => {
  const verdict = validateGltfDocument(geometryDoc(), { baseUrl: BASE });
  assert.deepEqual(verdict.errors, []);
  assert.equal(verdict.stats.vertices, 3);
});

test('an accessor with no bufferView is refused, so a tiny file cannot ask for gigabytes', () => {
  const accessors = [];
  const primitives = [];
  for (let i = 0; i < 2048; i++) {
    accessors.push({ componentType: 5126, count: 2_000_000, type: 'VEC3' });
    primitives.push({ attributes: { POSITION: i } });
  }
  const doc = geometryDoc({ accessors, primitives });
  assert.ok(JSON.stringify(doc).length < 200_000);
  const verdict = validateGltfDocument(doc, { baseUrl: BASE });
  assert.equal(verdict.ok, false);
  assert.match(verdict.errors.join('\n'), /accessors\[0\] needs a bufferView/);
});

test('sparse accessors are refused', () => {
  const doc = geometryDoc();
  doc.accessors[0].sparse = { count: 1, indices: { bufferView: 1, componentType: 5123 }, values: { bufferView: 0 } };
  const verdict = validateGltfDocument(doc, { baseUrl: BASE });
  assert.match(verdict.errors.join('\n'), /accessors\[0\]\.sparse is not supported/);
});

test('an accessor must fit inside its bufferView', () => {
  const tooMany = geometryDoc();
  tooMany.accessors[0].count = 4; // 48 bytes wanted, view holds 36
  assert.match(validateGltfDocument(tooMany, { baseUrl: BASE }).errors.join('\n'), /accessors\[0\] runs past the end of its bufferView/);

  const offset = geometryDoc();
  offset.accessors[0].byteOffset = 4;
  assert.match(validateGltfDocument(offset, { baseUrl: BASE }).errors.join('\n'), /accessors\[0\] runs past the end of its bufferView/);

  const strided = geometryDoc({ bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36, byteStride: 16 }, { buffer: 0, byteOffset: 36, byteLength: 6 }] });
  assert.match(validateGltfDocument(strided, { baseUrl: BASE }).errors.join('\n'), /accessors\[0\] runs past the end of its bufferView/);

  const exact = geometryDoc({ bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 44, byteStride: 16 }, { buffer: 0, byteOffset: 44, byteLength: 6 }] });
  assert.deepEqual(validateGltfDocument(exact, { baseUrl: BASE }).errors, []);
});

test('accessor component and element types must be known', () => {
  const badComponent = geometryDoc();
  badComponent.accessors[0].componentType = 5130;
  assert.match(validateGltfDocument(badComponent, { baseUrl: BASE }).errors.join('\n'), /accessors\[0\]\.componentType/);
  const badType = geometryDoc();
  badType.accessors[0].type = 'VEC9';
  assert.match(validateGltfDocument(badType, { baseUrl: BASE }).errors.join('\n'), /accessors\[0\]\.type/);
  const badStride = geometryDoc({ bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36, byteStride: 2 }, { buffer: 0, byteOffset: 36, byteLength: 6 }] });
  assert.match(validateGltfDocument(badStride, { baseUrl: BASE }).errors.join('\n'), /byteStride/);
});

test('primitives must point at real accessors and stay inside the vertex budget', () => {
  const dangling = geometryDoc({ primitives: [{ attributes: { POSITION: 7 } }] });
  assert.match(validateGltfDocument(dangling, { baseUrl: BASE }).errors.join('\n'), /POSITION is out of range/);

  const danglingIndex = geometryDoc({ primitives: [{ attributes: { POSITION: 0 }, indices: 9 }] });
  assert.match(validateGltfDocument(danglingIndex, { baseUrl: BASE }).errors.join('\n'), /indices is out of range/);

  // One real accessor drawn by many primitives: the data is small, the draw cost is not.
  const primitives = Array.from({ length: 2000 }, () => ({ attributes: { POSITION: 0 }, indices: 1 }));
  const limits = { ...GLTF_LIMITS, maxTotalVertices: 5000 };
  const verdict = validateGltfDocument(geometryDoc({ primitives }), { baseUrl: BASE, limits });
  assert.match(verdict.errors.join('\n'), /primitives draw 6000 vertices, maximum is 5000/);
});

test('node graphs with cycles, shared children or bad indices are refused', () => {
  const selfLoop = geometryDoc({ nodes: [{ children: [0] }] });
  assert.match(validateGltfDocument(selfLoop, { baseUrl: BASE }).errors.join('\n'), /nodes\[0\]/);
  const ring = geometryDoc({ nodes: [{ children: [1] }, { children: [0] }] });
  assert.equal(validateGltfDocument(ring, { baseUrl: BASE }).ok, false);
  const shared = geometryDoc({ nodes: [{ children: [2] }, { children: [2] }, { mesh: 0 }] });
  assert.match(validateGltfDocument(shared, { baseUrl: BASE }).errors.join('\n'), /more than one parent/);
  const missing = geometryDoc({ nodes: [{ children: [5] }] });
  assert.match(validateGltfDocument(missing, { baseUrl: BASE }).errors.join('\n'), /children\[0\] is out of range/);
  const tree = geometryDoc({ nodes: [{ children: [1, 2] }, { mesh: 0 }, { children: [3] }, {}] });
  assert.deepEqual(validateGltfDocument(tree, { baseUrl: BASE }).errors, []);
});

test('a node chain deeper than the limit is refused without recursion', () => {
  const nodes = Array.from({ length: 2000 }, (_, i) => (i < 1999 ? { children: [i + 1] } : {}));
  const verdict = validateGltfDocument(geometryDoc({ nodes }), { baseUrl: BASE });
  assert.match(verdict.errors.join('\n'), /nested deeper than/);
});
