// Untrusted-input policy for glTF pieces. Pure functions only (no DOM, no WebGL, no Three.js)
// so every rule here is unit-tested under node:test.
//
// A piece is a text .gltf (or binary .glb) submitted by a contributor. Before any of it reaches the
// renderer we check that it cannot make the page fetch anything outside this project, and that its
// declared sizes stay within fixed caps.

export const GLTF_LIMITS = Object.freeze({
  maxFileBytes: 8 * 1024 * 1024, // same ceiling the desk check enforces on a submitted bundle
  maxBufferBytes: 8 * 1024 * 1024, // total decoded bytes across all buffers
  maxBuffers: 8,
  maxBufferViews: 4096,
  maxAccessors: 4096,
  maxAccessorCount: 2_000_000, // elements in one accessor
  maxMeshes: 512,
  maxPrimitives: 2048,
  maxNodes: 2048,
  maxNodeDepth: 64,
  maxTotalVertices: 2_000_000, // summed over every primitive, so shared accessors count each time they are drawn
  maxTotalIndices: 6_000_000,
  maxMaterials: 256,
  maxTextures: 128,
  maxImages: 64,
  maxImageDimension: 4096, // a larger encoded image is refused before it is decoded
  maxImagePixels: 4096 * 4096,
});

const ALLOWED_DATA_MIME = new Set([
  'application/octet-stream',
  'application/gltf-buffer',
  'image/png',
  'image/jpeg',
  'image/webp',
]);

const SCHEME_RE = /^[a-zA-Z][a-zA-Z0-9+.-]*:/;
// eslint-disable-next-line no-control-regex
const CONTROL_RE = /[\u0000-\u001f\u007f]/;

export class GltfPolicyError extends Error {
  constructor(message) {
    super(message);
    this.name = 'GltfPolicyError';
  }
}

function fail(message) {
  return { ok: false, reason: message };
}

// Decides whether a `uri` found inside a glTF (buffers[].uri, images[].uri) may be fetched.
// Allowed: base64 `data:` URIs of a known media type, and relative paths that resolve to the
// same origin and stay inside the directory of the piece (or `projectRoot` when given).
// Everything else is refused: other schemes, `//host`, absolute paths, backslashes, `..` escapes.
export function checkResourceUri(uri, { baseUrl, projectRoot } = {}) {
  if (typeof uri !== 'string' || uri.length === 0) return fail('uri must be a non-empty string');
  if (uri.length > 16 * 1024 * 1024) return fail('uri is too long');

  if (/^data:/i.test(uri)) {
    const comma = uri.indexOf(',');
    if (comma < 0) return fail('data uri has no payload');
    const header = uri.slice(5, comma).toLowerCase().replace(/\s+/g, '');
    const parts = header.split(';');
    const mime = parts[0];
    if (!ALLOWED_DATA_MIME.has(mime)) return fail(`data uri media type "${mime}" is not allowed`);
    if (parts[parts.length - 1] !== 'base64') return fail('data uri must be base64');
    return { ok: true, kind: 'data', mime };
  }

  const head = uri.slice(0, 2048);
  if (CONTROL_RE.test(head) || head !== head.trim()) return fail('uri has control characters or padding');
  if (SCHEME_RE.test(head)) return fail(`uri scheme "${head.slice(0, head.indexOf(':') + 1)}" is not allowed`);
  if (head.startsWith('/') || head.startsWith('\\')) return fail('uri must be relative to the piece');
  if (head.includes('\\')) return fail('uri must not contain backslashes');
  if (uri.length > 512) return fail('relative uri is too long');
  if (/[?#]/.test(uri)) return fail('uri must not carry a query or fragment');

  let decoded;
  try {
    decoded = decodeURIComponent(uri);
  } catch {
    return fail('uri has invalid percent-encoding');
  }
  // Decode twice so a double-encoded "%252e%252e" cannot slip through a later decode.
  let twice = decoded;
  try {
    twice = decodeURIComponent(decoded);
  } catch { /* keep the single decode */ }
  for (const candidate of [decoded, twice]) {
    if (CONTROL_RE.test(candidate) || candidate.includes('\\')) return fail('uri decodes to a forbidden character');
    if (SCHEME_RE.test(candidate) || candidate.startsWith('/')) return fail('uri decodes to an absolute reference');
    for (const seg of candidate.split('/')) {
      if (seg === '..') return fail('uri must not contain ".." segments');
    }
  }

  if (baseUrl) {
    let base;
    let resolved;
    try {
      base = new URL(baseUrl);
      resolved = new URL(uri, base);
    } catch {
      return fail('uri cannot be resolved');
    }
    if (resolved.origin !== base.origin) return fail('uri resolves to another origin');
    let root = base.pathname.slice(0, base.pathname.lastIndexOf('/') + 1);
    if (projectRoot) {
      try {
        root = new URL(projectRoot, base).pathname;
      } catch {
        return fail('project root cannot be resolved');
      }
      if (!root.endsWith('/')) root += '/';
    }
    if (!resolved.pathname.startsWith(root)) return fail('uri escapes the project directory');
    return { ok: true, kind: 'relative', url: resolved.href };
  }
  return { ok: true, kind: 'relative' };
}

// Decoded byte length of a base64 payload without decoding it.
export function base64DecodedLength(b64) {
  const len = b64.length;
  if (len === 0) return 0;
  let pad = 0;
  if (b64.charCodeAt(len - 1) === 61) pad++;
  if (len > 1 && b64.charCodeAt(len - 2) === 61) pad++;
  return Math.max(0, Math.floor((len * 3) / 4) - pad);
}

// Reads width/height from the first bytes of a PNG, JPEG or WebP without decoding the picture.
// Returns null when the header is not recognised.
export function sniffImageSize(bytes) {
  if (!bytes || bytes.length < 16) return null;
  const u8 = bytes;
  const be32 = (o) => ((u8[o] << 24) | (u8[o + 1] << 16) | (u8[o + 2] << 8) | u8[o + 3]) >>> 0;
  const be16 = (o) => (u8[o] << 8) | u8[o + 1];
  const le16 = (o) => u8[o] | (u8[o + 1] << 8);
  const le24 = (o) => u8[o] | (u8[o + 1] << 8) | (u8[o + 2] << 16);

  if (u8[0] === 0x89 && u8[1] === 0x50 && u8[2] === 0x4e && u8[3] === 0x47) {
    if (u8.length < 24) return null;
    return { type: 'png', width: be32(16), height: be32(20) };
  }
  if (u8[0] === 0xff && u8[1] === 0xd8) {
    let o = 2;
    while (o + 9 < u8.length) {
      if (u8[o] !== 0xff) { o++; continue; }
      const marker = u8[o + 1];
      if (marker === 0xff) { o++; continue; }
      if (marker === 0xd8 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) { o += 2; continue; }
      const len = be16(o + 2);
      if (len < 2) return null;
      const isSof = marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc;
      if (isSof) return { type: 'jpeg', width: be16(o + 7), height: be16(o + 5) };
      o += 2 + len;
    }
    return null;
  }
  if (u8[0] === 0x52 && u8[1] === 0x49 && u8[2] === 0x46 && u8[3] === 0x46
    && u8[8] === 0x57 && u8[9] === 0x45 && u8[10] === 0x42 && u8[11] === 0x50) {
    if (u8.length < 30) return null;
    const tag = String.fromCharCode(u8[12], u8[13], u8[14], u8[15]);
    if (tag === 'VP8X') return { type: 'webp', width: le24(24) + 1, height: le24(27) + 1 };
    if (tag === 'VP8 ') return { type: 'webp', width: le16(26) & 0x3fff, height: le16(28) & 0x3fff };
    if (tag === 'VP8L') {
      const b0 = u8[21]; const b1 = u8[22]; const b2 = u8[23]; const b3 = u8[24];
      return {
        type: 'webp',
        width: 1 + (((b1 & 0x3f) << 8) | b0),
        height: 1 + (((b3 & 0x0f) << 10) | (b2 << 2) | ((b1 & 0xc0) >> 6)),
      };
    }
  }
  return null;
}

export function checkImageSize(size, limits = GLTF_LIMITS) {
  if (!size) return fail('image header is not a recognised PNG, JPEG or WebP');
  const { width, height } = size;
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1) {
    return fail('image has invalid dimensions');
  }
  if (width > limits.maxImageDimension || height > limits.maxImageDimension) {
    return fail(`image is ${width}x${height}, larger than ${limits.maxImageDimension} per side`);
  }
  if (width * height > limits.maxImagePixels) return fail(`image has more than ${limits.maxImagePixels} pixels`);
  return { ok: true, width, height };
}

const COMPONENT_BYTES = new Map([[5120, 1], [5121, 1], [5122, 2], [5123, 2], [5125, 4], [5126, 4]]);
const TYPE_COMPONENTS = new Map([['SCALAR', 1], ['VEC2', 2], ['VEC3', 3], ['VEC4', 4], ['MAT2', 4], ['MAT3', 9], ['MAT4', 16]]);

// Walks the node graph without recursion. Every child index must exist, a node may have one parent
// at most (which also rules out cycles), and no chain may be deeper than the limit.
function checkNodeGraph(nodes, limits, errors) {
  const parent = new Array(nodes.length).fill(-1);
  let sound = true;
  nodes.forEach((n, i) => {
    if (n?.children === undefined) return;
    if (!Array.isArray(n.children)) {
      errors.push(`nodes[${i}].children must be an array`);
      sound = false;
      return;
    }
    n.children.forEach((c, k) => {
      if (!isCount(c) || c >= nodes.length) {
        errors.push(`nodes[${i}].children[${k}] is out of range`);
        sound = false;
      } else if (c === i) {
        errors.push(`nodes[${i}] lists itself as a child`);
        sound = false;
      } else if (parent[c] !== -1) {
        errors.push(`nodes[${c}] has more than one parent`);
        sound = false;
      } else {
        parent[c] = i;
      }
    });
  });
  if (!sound) return;
  // With one parent per node, climbing from any node either reaches a root or loops; the step cap catches both.
  for (let i = 0; i < nodes.length; i++) {
    let depth = 0;
    for (let at = parent[i]; at !== -1; at = parent[at]) {
      if (++depth > limits.maxNodeDepth) {
        errors.push(`nodes[${i}] is nested deeper than ${limits.maxNodeDepth} levels or sits on a cycle`);
        return;
      }
    }
  }
}

function isCount(n) {
  return Number.isInteger(n) && n >= 0;
}

function arr(doc, key, max, errors) {
  const v = doc[key];
  if (v === undefined) return [];
  if (!Array.isArray(v)) {
    errors.push(`${key} must be an array`);
    return [];
  }
  if (v.length > max) errors.push(`${key} has ${v.length} entries, maximum is ${max}`);
  return v;
}

// Structural validation of a parsed glTF JSON document against the URI policy and the caps.
// Returns { ok, errors, stats }. Does not decode buffers or images.
export function validateGltfDocument(doc, { limits: given = GLTF_LIMITS, baseUrl, projectRoot, glbBinBytes = 0 } = {}) {
  const limits = { ...GLTF_LIMITS, ...given }; // a caller's partial limits never switch a cap off
  const errors = [];
  const stats = { bufferBytes: 0, accessors: 0, meshes: 0, primitives: 0, vertices: 0, indices: 0, textures: 0, images: 0, nodes: 0 };
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) {
    return { ok: false, errors: ['glTF root must be a JSON object'], stats };
  }
  if (!doc.asset || typeof doc.asset !== 'object' || !/^2\.\d+$/.test(String(doc.asset.version ?? ''))) {
    errors.push('asset.version must be 2.x');
  }

  const buffers = arr(doc, 'buffers', limits.maxBuffers, errors);
  const bufferViews = arr(doc, 'bufferViews', limits.maxBufferViews, errors);
  const accessors = arr(doc, 'accessors', limits.maxAccessors, errors);
  const meshes = arr(doc, 'meshes', limits.maxMeshes, errors);
  const nodes = arr(doc, 'nodes', limits.maxNodes, errors);
  const materials = arr(doc, 'materials', limits.maxMaterials, errors);
  const textures = arr(doc, 'textures', limits.maxTextures, errors);
  const images = arr(doc, 'images', limits.maxImages, errors);
  void materials;

  const bufferLengths = [];
  buffers.slice(0, limits.maxBuffers).forEach((b, i) => {
    const declared = b?.byteLength;
    if (!isCount(declared)) {
      errors.push(`buffers[${i}].byteLength must be a non-negative integer`);
      bufferLengths.push(0);
      return;
    }
    let actual = declared;
    if (b.uri === undefined) {
      if (i !== 0 || glbBinBytes <= 0) errors.push(`buffers[${i}] has no uri`);
      else if (declared > glbBinBytes) errors.push(`buffers[${i}].byteLength exceeds the GLB binary chunk`);
    } else {
      const verdict = checkResourceUri(b.uri, { baseUrl, projectRoot });
      if (!verdict.ok) {
        errors.push(`buffers[${i}].uri refused: ${verdict.reason}`);
      } else if (verdict.kind === 'data') {
        actual = base64DecodedLength(b.uri.slice(b.uri.indexOf(',') + 1));
        if (actual < declared) errors.push(`buffers[${i}] payload is shorter than its byteLength`);
      }
    }
    bufferLengths.push(Math.min(declared, actual));
    stats.bufferBytes += Math.max(declared, actual);
  });
  if (stats.bufferBytes > limits.maxBufferBytes) {
    errors.push(`buffers total ${stats.bufferBytes} bytes, maximum is ${limits.maxBufferBytes}`);
  }

  bufferViews.slice(0, limits.maxBufferViews).forEach((bv, i) => {
    const off = bv?.byteOffset ?? 0;
    if (!isCount(bv?.buffer) || bv.buffer >= buffers.length) {
      errors.push(`bufferViews[${i}].buffer is out of range`);
      return;
    }
    if (!isCount(off) || !isCount(bv.byteLength) || off + bv.byteLength > bufferLengths[bv.buffer]) {
      errors.push(`bufferViews[${i}] runs past the end of its buffer`);
    }
  });

  stats.accessors = accessors.length;
  // Every accessor must be backed by real bytes. One without a bufferView (or a sparse one) makes the
  // loader allocate count * elementSize of zeros, which a few-KB file could push to gigabytes.
  const accessorCounts = [];
  accessors.slice(0, limits.maxAccessors).forEach((a, i) => {
    accessorCounts.push(0);
    if (!a || typeof a !== 'object') {
      errors.push(`accessors[${i}] must be an object`);
      return;
    }
    if (!isCount(a.count) || a.count > limits.maxAccessorCount) {
      errors.push(`accessors[${i}].count must be 0..${limits.maxAccessorCount}`);
      return;
    }
    const componentBytes = COMPONENT_BYTES.get(a.componentType);
    const components = TYPE_COMPONENTS.get(a.type);
    if (!componentBytes) errors.push(`accessors[${i}].componentType is not a glTF component type`);
    if (!components) errors.push(`accessors[${i}].type is not a glTF element type`);
    if (a.sparse !== undefined) errors.push(`accessors[${i}].sparse is not supported`);
    if (a.bufferView === undefined) {
      errors.push(`accessors[${i}] needs a bufferView`);
      return;
    }
    if (!isCount(a.bufferView) || a.bufferView >= bufferViews.length) {
      errors.push(`accessors[${i}].bufferView is out of range`);
      return;
    }
    if (!componentBytes || !components) return;
    const bv = bufferViews[a.bufferView];
    const elementBytes = componentBytes * components;
    const offset = a.byteOffset ?? 0;
    let stride = elementBytes;
    if (bv?.byteStride !== undefined) {
      if (!isCount(bv.byteStride) || bv.byteStride < elementBytes || bv.byteStride > 252) {
        errors.push(`accessors[${i}]: bufferViews[${a.bufferView}].byteStride must be ${elementBytes}..252`);
        return;
      }
      stride = bv.byteStride;
    }
    const needed = a.count === 0 ? 0 : offset + (a.count - 1) * stride + elementBytes;
    if (!isCount(offset) || !isCount(bv?.byteLength) || needed > bv.byteLength) {
      errors.push(`accessors[${i}] runs past the end of its bufferView`);
      return;
    }
    accessorCounts[i] = a.count;
  });

  stats.meshes = meshes.length;
  let primitiveErrors = 0;
  meshes.slice(0, limits.maxMeshes).forEach((m, mi) => {
    const prims = Array.isArray(m?.primitives) ? m.primitives : [];
    stats.primitives += prims.length;
    if (stats.primitives > limits.maxPrimitives) return;
    prims.forEach((prim, pi) => {
      const where = `meshes[${mi}].primitives[${pi}]`;
      const note = (message) => {
        if (primitiveErrors++ < 8) errors.push(message);
      };
      const refs = [];
      const attributes = prim?.attributes && typeof prim.attributes === 'object' ? prim.attributes : {};
      for (const [name, index] of Object.entries(attributes)) refs.push([`attributes.${name}`, index]);
      for (const [ti, target] of (Array.isArray(prim?.targets) ? prim.targets : []).entries()) {
        for (const [name, index] of Object.entries(target && typeof target === 'object' ? target : {})) {
          refs.push([`targets[${ti}].${name}`, index]);
        }
      }
      for (const [name, index] of refs) {
        if (!isCount(index) || index >= accessors.length) note(`${where}.${name.replace('attributes.', '')} is out of range`);
      }
      const position = attributes.POSITION;
      const vertexCount = isCount(position) && position < accessorCounts.length ? accessorCounts[position] : 0;
      stats.vertices += vertexCount;
      if (prim?.indices === undefined) {
        stats.indices += vertexCount;
      } else if (!isCount(prim.indices) || prim.indices >= accessors.length) {
        note(`${where}.indices is out of range`);
      } else {
        stats.indices += accessorCounts[prim.indices] ?? 0;
      }
    });
  });
  if (stats.primitives > limits.maxPrimitives) {
    errors.push(`meshes carry ${stats.primitives} primitives, maximum is ${limits.maxPrimitives}`);
  }
  if (stats.vertices > limits.maxTotalVertices) {
    errors.push(`primitives draw ${stats.vertices} vertices, maximum is ${limits.maxTotalVertices}`);
  }
  if (stats.indices > limits.maxTotalIndices) {
    errors.push(`primitives draw ${stats.indices} indices, maximum is ${limits.maxTotalIndices}`);
  }
  checkNodeGraph(nodes.slice(0, limits.maxNodes), limits, errors);
  stats.nodes = nodes.length;
  stats.textures = textures.length;
  stats.images = images.length;

  images.slice(0, limits.maxImages).forEach((im, i) => {
    if (im?.uri !== undefined) {
      const verdict = checkResourceUri(im.uri, { baseUrl, projectRoot });
      if (!verdict.ok) errors.push(`images[${i}].uri refused: ${verdict.reason}`);
      else if (verdict.kind === 'data' && !verdict.mime.startsWith('image/')) {
        errors.push(`images[${i}].uri must be an image media type`);
      }
    } else if (!isCount(im?.bufferView) || im.bufferView >= bufferViews.length) {
      errors.push(`images[${i}] needs a uri or a valid bufferView`);
    }
  });

  return { ok: errors.length === 0, errors: errors.slice(0, 20), stats };
}

function base64ToBytes(b64, maxBytes) {
  const slice = maxBytes ? b64.slice(0, Math.ceil(maxBytes / 3) * 4) : b64;
  if (typeof Buffer !== 'undefined') {
    const buf = Buffer.from(slice, 'base64');
    return new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
  }
  const bin = atob(slice);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

// Checks the encoded dimensions of every image embedded in the document (data URI or bufferView)
// before anything is handed to an image decoder. `getBufferBytes(index)` returns the decoded bytes
// of a buffer, or null when they are not available locally (an external relative file).
export function checkEmbeddedImages(doc, getBufferBytes, limits = GLTF_LIMITS) {
  const errors = [];
  const sizes = [];
  const images = Array.isArray(doc?.images) ? doc.images : [];
  images.forEach((im, i) => {
    let head = null;
    if (typeof im?.uri === 'string') {
      if (!/^data:/i.test(im.uri)) return; // external relative file: checked after decode
      head = base64ToBytes(im.uri.slice(im.uri.indexOf(',') + 1), 65536);
    } else if (Number.isInteger(im?.bufferView)) {
      const bv = doc.bufferViews?.[im.bufferView];
      const bytes = bv ? getBufferBytes(bv.buffer) : null;
      if (!bytes) return;
      const off = bv.byteOffset ?? 0;
      head = bytes.subarray(off, off + Math.min(bv.byteLength, 65536));
    }
    const verdict = checkImageSize(sniffImageSize(head), limits);
    if (!verdict.ok) errors.push(`images[${i}] refused: ${verdict.reason}`);
    else sizes.push({ index: i, width: verdict.width, height: verdict.height });
  });
  return { ok: errors.length === 0, errors, sizes };
}

const GLB_MAGIC = 0x46546c67;
const CHUNK_JSON = 0x4e4f534a;
const CHUNK_BIN = 0x004e4942;

// Splits a GLB container into its JSON text and binary chunk, with bounds checks on every length.
export function readGlbChunks(arrayBuffer, limits = GLTF_LIMITS) {
  const bytes = arrayBuffer instanceof Uint8Array ? arrayBuffer : new Uint8Array(arrayBuffer);
  if (bytes.byteLength > limits.maxFileBytes) throw new GltfPolicyError('GLB file is too large');
  if (bytes.byteLength < 20) throw new GltfPolicyError('GLB file is truncated');
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (view.getUint32(0, true) !== GLB_MAGIC) throw new GltfPolicyError('Invalid GLB header');
  if (view.getUint32(4, true) !== 2) throw new GltfPolicyError('Unsupported GLB version');
  const total = view.getUint32(8, true);
  if (total > bytes.byteLength) throw new GltfPolicyError('GLB length field exceeds the file');
  const jsonLen = view.getUint32(12, true);
  if (view.getUint32(16, true) !== CHUNK_JSON) throw new GltfPolicyError('Missing GLB JSON chunk');
  if (20 + jsonLen > total) throw new GltfPolicyError('GLB JSON chunk runs past the file');
  const jsonText = new TextDecoder().decode(bytes.subarray(20, 20 + jsonLen));
  let bin = null;
  const binOff = 20 + jsonLen;
  if (binOff + 8 <= total) {
    const binLen = view.getUint32(binOff, true);
    if (view.getUint32(binOff + 4, true) !== CHUNK_BIN) throw new GltfPolicyError('Missing GLB BIN chunk');
    if (binOff + 8 + binLen > total) throw new GltfPolicyError('GLB BIN chunk runs past the file');
    bin = bytes.subarray(binOff + 8, binOff + 8 + binLen);
  }
  return { jsonText, bin };
}

// One call that takes the raw text of a .gltf and returns the parsed, policy-checked document.
// Throws GltfPolicyError with every reason joined when the piece is refused.
export function parseAndCheckGltfText(text, { limits = GLTF_LIMITS, baseUrl, projectRoot, glbBin = null } = {}) {
  if (typeof text !== 'string') throw new GltfPolicyError('glTF payload must be text');
  if (text.length > limits.maxFileBytes) throw new GltfPolicyError(`glTF file is larger than ${limits.maxFileBytes} bytes`);
  let doc;
  try {
    doc = JSON.parse(text);
  } catch (err) {
    throw new GltfPolicyError(`glTF is not valid JSON: ${err.message}`);
  }
  const verdict = validateGltfDocument(doc, { limits, baseUrl, projectRoot, glbBinBytes: glbBin ? glbBin.byteLength : 0 });
  if (!verdict.ok) throw new GltfPolicyError(`glTF refused: ${verdict.errors.join('; ')}`);

  const decoded = new Map();
  const getBufferBytes = (index) => {
    if (decoded.has(index)) return decoded.get(index);
    const b = doc.buffers?.[index];
    let bytes = null;
    if (b && b.uri === undefined && index === 0 && glbBin) bytes = glbBin;
    else if (b && typeof b.uri === 'string' && /^data:/i.test(b.uri)) bytes = base64ToBytes(b.uri.slice(b.uri.indexOf(',') + 1));
    decoded.set(index, bytes);
    return bytes;
  };
  const imgs = checkEmbeddedImages(doc, getBufferBytes, limits);
  if (!imgs.ok) throw new GltfPolicyError(`glTF refused: ${imgs.errors.join('; ')}`);
  return { doc, stats: verdict.stats, imageSizes: imgs.sizes };
}
