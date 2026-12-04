// Deterministic pure-Node glTF 2.0 (embedded JSON and binary GLB) geometry parser and inspector.
// Uses strict duplicate-key-rejecting JSON parsing, reads float32 POSITION vertices and INDICES
// directly from embedded base64 data-URI buffers, requires a single valid scene graph with no
// multi-parent or orphan nodes, welds vertices at 1 mm to deduplicate triangles and reject
// parallel coincident surfaces closer than 1 mm, extracts welded triangle islands for real 2 mm
// contact connectivity, validates PBR materials, texture/sampler index ranges, and header-only
// PNG/JPEG image bounds.
import { createHash } from 'node:crypto';
import { parseStrictJson } from './strict-json.mjs';

const GLB_MAGIC = 0x46546c67; // "glTF"
const CHUNK_JSON = 0x4e4f534a; // "JSON"
const CHUNK_BIN = 0x004e4942; // "BIN\0"
const utf8 = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });

export const MAX_GLTF_BYTES = 8 * 1024 * 1024; // 2 MiB Rung 1 bundle cap
const MAX_GLB_BYTES = 8 * 1024 * 1024;
const MAX_JSON_CHUNK = 2 * 1024 * 1024;
const HARD_MAX_TRIANGLES = 120_000;
const HARD_MAX_VERTICES = 200_000;
const MAX_NODES = 2048;
const MAX_EXTRAS_BYTES = 4096;
const MAX_DUPLICATE_TRI_RATIO = 0.02;
const MAX_COINCIDENT_SURFACE_RATIO = 0.05;
const COINCIDENT_DIST_M = 0.001; // 1 mm
const COINCIDENT_NORMAL_DOT = Math.cos((5 * Math.PI) / 180); // ~0.9961947
const OFF_AXIS_COS_5_DEG = Math.cos((5 * Math.PI) / 180); // ~0.9961947

const KNOWN_ROOT_KEYS = new Set([
  'asset', 'scene', 'scenes', 'nodes', 'meshes', 'materials', 'textures', 'images',
  'samplers', 'buffers', 'bufferViews', 'accessors', 'cameras', 'skins', 'animations',
  'lights', 'extensions', 'extensionsUsed', 'extensionsRequired', 'extras',
]);
const KNOWN_NODE_KEYS = new Set([
  'camera', 'children', 'skin', 'matrix', 'mesh', 'rotation', 'scale', 'translation',
  'weights', 'name', 'extensions', 'extras',
]);
const KNOWN_OBJECT_KEYS = {
  root: KNOWN_ROOT_KEYS,
  asset: new Set(['copyright', 'generator', 'version', 'minVersion', 'extensions', 'extras']),
  scene: new Set(['nodes', 'name', 'extensions', 'extras']),
  node: KNOWN_NODE_KEYS,
  mesh: new Set(['primitives', 'weights', 'name', 'extensions', 'extras']),
  primitive: new Set(['attributes', 'indices', 'material', 'mode', 'targets', 'extensions', 'extras']),
  material: new Set([
    'name', 'pbrMetallicRoughness', 'normalTexture', 'occlusionTexture', 'emissiveTexture',
    'emissiveFactor', 'alphaMode', 'alphaCutoff', 'doubleSided', 'extensions', 'extras',
  ]),
  pbrMetallicRoughness: new Set([
    'baseColorFactor', 'baseColorTexture', 'metallicFactor', 'roughnessFactor',
    'metallicRoughnessTexture', 'extensions', 'extras',
  ]),
  textureInfo: new Set(['index', 'texCoord', 'scale', 'strength', 'extensions', 'extras']),
  texture: new Set(['sampler', 'source', 'name', 'extensions', 'extras']),
  image: new Set(['uri', 'mimeType', 'bufferView', 'name', 'extensions', 'extras']),
  sampler: new Set(['magFilter', 'minFilter', 'wrapS', 'wrapT', 'name', 'extensions', 'extras']),
  buffer: new Set(['uri', 'byteLength', 'name', 'extensions', 'extras']),
  bufferView: new Set(['buffer', 'byteOffset', 'byteLength', 'byteStride', 'target', 'name', 'extensions', 'extras']),
  accessor: new Set([
    'bufferView', 'byteOffset', 'componentType', 'normalized', 'count', 'type',
    'max', 'min', 'sparse', 'name', 'extensions', 'extras',
  ]),
  KHR_texture_transform: new Set(['offset', 'rotation', 'scale', 'texCoord', 'extras']),
  KHR_materials_emissive_strength: new Set(['emissiveStrength', 'extras']),
};
const ROOT_ARRAY_SCHEMAS = {
  scenes: 'scene',
  nodes: 'node',
  meshes: 'mesh',
  materials: 'material',
  textures: 'texture',
  images: 'image',
  samplers: 'sampler',
  buffers: 'buffer',
  bufferViews: 'bufferView',
  accessors: 'accessor',
};
const MAX_STRING_META_CHARS = 256;

// KHR_mesh_quantization is intentionally excluded so checker and offline page loader decode
// identical unquantized float32 POSITION accessors.
export const ALLOWED_EXTENSIONS = new Set([
  'KHR_texture_transform',
  'KHR_materials_emissive_strength',
  'KHR_materials_clearcoat',
]);

const DATA_BUFFER_URI_RE = /^data:application\/(?:octet-stream|gltf-buffer);base64,([A-Za-z0-9+/]+={0,2})$/;
const DATA_IMAGE_URI_RE = /^data:image\/([a-z0-9.+-]+);base64,([A-Za-z0-9+/]+={0,2})$/i;

function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function validIndex(index, collection) {
  return Number.isInteger(index) && index >= 0 && index < collection.length;
}

function decodeBase64Strict(b64) {
  if (!b64 || b64.length % 4 !== 0) return null;
  if (!/^[A-Za-z0-9+/]+={0,2}$/.test(b64)) return null;
  const buf = Buffer.from(b64, 'base64');
  const pad = b64.endsWith('==') ? 2 : b64.endsWith('=') ? 1 : 0;
  const expectedLen = (b64.length / 4) * 3 - pad;
  if (buf.length !== expectedLen) return null;
  return buf;
}

// Header-only PNG & JPEG dimension reader (no pixel decoding, constant-time bounded walk).
export function inspectImageHeader(buf) {
  if (!Buffer.isBuffer(buf) || buf.length < 12) {
    return { ok: false, format: 'unknown', reason: 'image buffer is empty or truncated' };
  }
  if (
    buf.length >= 24 &&
    buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47 &&
    buf[4] === 0x0d && buf[5] === 0x0a && buf[6] === 0x1a && buf[7] === 0x0a
  ) {
    const ihdrLen = buf.readUInt32BE(8);
    const ihdrTag = buf.subarray(12, 16).toString('ascii');
    if (ihdrLen !== 13 || ihdrTag !== 'IHDR') {
      return { ok: false, format: 'image/png', reason: 'PNG header is malformed (missing IHDR chunk)' };
    }
    const width = buf.readUInt32BE(16);
    const height = buf.readUInt32BE(20);
    if (width < 1 || height < 1) {
      return { ok: false, format: 'image/png', reason: `PNG has invalid dimensions ${width}x${height}` };
    }
    return { ok: true, format: 'image/png', width, height };
  }

  if (buf[0] === 0xff && buf[1] === 0xd8) {
    let off = 2;
    let segments = 0;
    while (off + 3 < buf.length && segments < 256) {
      while (off < buf.length && buf[off] === 0xff) off += 1;
      if (off >= buf.length) break;
      const marker = buf[off++];
      segments += 1;
      if (marker === 0x01 || (marker >= 0xd0 && marker <= 0xd8)) continue;
      if (marker === 0xd9 || marker === 0xda) break;
      if (off + 2 > buf.length) break;
      const segLen = buf.readUInt16BE(off);
      if (segLen < 2 || off + segLen > buf.length) {
        return { ok: false, format: 'image/jpeg', reason: 'JPEG segment length is truncated or invalid' };
      }
      const isSof =
        (marker >= 0xc0 && marker <= 0xc3) ||
        (marker >= 0xc5 && marker <= 0xc7) ||
        (marker >= 0xc9 && marker <= 0xcb) ||
        (marker >= 0xcd && marker <= 0xcf);
      if (isSof) {
        if (segLen < 7) {
          return { ok: false, format: 'image/jpeg', reason: 'JPEG SOF header is truncated' };
        }
        const height = buf.readUInt16BE(off + 3);
        const width = buf.readUInt16BE(off + 5);
        if (width < 1 || height < 1) {
          return { ok: false, format: 'image/jpeg', reason: `JPEG has invalid dimensions ${width}x${height}` };
        }
        return { ok: true, format: 'image/jpeg', width, height };
      }
      off += segLen;
    }
    return { ok: false, format: 'image/jpeg', reason: 'JPEG header missing SOF frame dimensions' };
  }

  const head4 = buf.subarray(0, 4).toString('ascii');
  if (head4 === 'RIFF' && buf.subarray(8, 12).toString('ascii') === 'WEBP') {
    return { ok: false, format: 'image/webp', reason: 'found image/webp, only image/png or image/jpeg is allowed' };
  }
  if (head4 === 'GIF8') {
    return { ok: false, format: 'image/gif', reason: 'found image/gif, only image/png or image/jpeg is allowed' };
  }
  if (buf.subarray(0, 2).toString('ascii') === 'BM') {
    return { ok: false, format: 'image/bmp', reason: 'found image/bmp, only image/png or image/jpeg is allowed' };
  }
  return { ok: false, format: 'unknown', reason: 'embedded image is not a valid PNG or JPEG header' };
}

function checkDocumentStructureAndLimits(doc) {
  // Disallowed scene features: accept empty [] (some exporters emit them), reject non-empty or non-array.
  for (const [field, singular] of [
    ['cameras', 'camera'],
    ['lights', 'light'],
    ['skins', 'skin'],
    ['animations', 'animation'],
  ]) {
    if (doc[field] !== undefined) {
      if (!Array.isArray(doc[field])) {
        return `found invalid ${field} field (expected absent or empty array), this slot allows 0 ${singular}(s)`;
      }
      if (doc[field].length > 0) {
        return `found ${doc[field].length} ${singular}(s), this slot allows 0`;
      }
    }
  }
  if (doc.extensions && Object.hasOwn(doc.extensions, 'KHR_lights_punctual')) {
    const n = Array.isArray(doc.extensions.KHR_lights_punctual?.lights)
      ? doc.extensions.KHR_lights_punctual.lights.length
      : 1;
    return `found ${n} punctual light(s) (KHR_lights_punctual), this slot allows 0`;
  }

  for (const key of ['extensionsRequired', 'extensionsUsed']) {
    if (Object.hasOwn(doc, key)) {
      if (!Array.isArray(doc[key])) return `glTF ${key} must be an array`;
      for (const ext of doc[key]) {
        if (ext === 'KHR_lights_punctual') {
          return 'found KHR_lights_punctual lights extension, this slot allows 0 lights';
        }
        if (ext === 'KHR_materials_unlit' || ext === 'KHR_materials_pbrSpecularGlossiness') {
          return `found non-PBR material extension '${ext}', only PBR metallic-roughness materials are allowed`;
        }
        if (!ALLOWED_EXTENSIONS.has(ext)) {
          return `disallowed glTF extension '${ext}' (allowed: ${[...ALLOWED_EXTENSIONS].join(', ')})`;
        }
      }
    }
  }

  // Recursive check: depth cap, extensions, total extras + unknown root/node keys size cap (4 KB),
  // and strict structural URI location rule (only real tree positions buffers[i].uri and images[i].uri).
  let structureError = null;
  let totalMetadataBytes = 0;

  const accountMetadataBytes = (child, label) => {
    const bytes = Buffer.byteLength(JSON.stringify(child), 'utf8');
    totalMetadataBytes += bytes;
    if (totalMetadataBytes > MAX_EXTRAS_BYTES) {
      structureError = `found ${totalMetadataBytes} bytes in glTF ${label}, maximum allowed is ${MAX_EXTRAS_BYTES} bytes`;
      return false;
    }
    return true;
  };

  const check = (value, depth, inExtras, path, { allowUri = false, schema = null, arrayElemSchema = null, arrayElemAllowUri = false } = {}) => {
    if (structureError) return false;
    if (depth > 64) {
      structureError = 'glTF JSON nesting depth exceeds limit 64';
      return false;
    }
    if (Array.isArray(value)) {
      for (let i = 0; i < value.length; i++) {
        if (!check(value[i], depth + 1, inExtras, `${path}[${i}]`, {
          allowUri: arrayElemAllowUri,
          schema: arrayElemSchema,
        })) return false;
      }
      return true;
    }
    if (!isObject(value)) return true;

    if (!inExtras && Object.hasOwn(value, 'extensions')) {
      if (!isObject(value.extensions)) {
        structureError = 'glTF extensions field must be an object';
        return false;
      }
      for (const ext of Object.keys(value.extensions)) {
        if (ext === 'KHR_lights_punctual') {
          structureError = 'found KHR_lights_punctual light on node, this slot allows 0 lights';
          return false;
        }
        if (ext === 'KHR_materials_unlit' || ext === 'KHR_materials_pbrSpecularGlossiness') {
          structureError = `found non-PBR material extension '${ext}', only PBR metallic-roughness materials are allowed`;
          return false;
        }
        if (!ALLOWED_EXTENSIONS.has(ext)) {
          structureError = `disallowed glTF extension '${ext}' (allowed: ${[...ALLOWED_EXTENSIONS].join(', ')})`;
          return false;
        }
      }
    }

    if (Object.hasOwn(value, 'uri') && !allowUri) {
      structureError = `glTF contains a disallowed URI at '${path || 'root'}'; URIs are only permitted at top-level buffers[i].uri and images[i].uri`;
      return false;
    }

    const knownKeys = !inExtras && schema ? KNOWN_OBJECT_KEYS[schema] : null;
    for (const [key, child] of Object.entries(value)) {
      const nextPath = `${path}.${key}`;
      const isUnknownKey = knownKeys ? !knownKeys.has(key) : false;
      const isLongMetaString = !inExtras && (key === 'name' || key === 'copyright' || key === 'generator') && typeof child === 'string' && child.length > MAX_STRING_META_CHARS;
      if ((key === 'extras' && !inExtras) || isUnknownKey || isLongMetaString) {
        const label = key === 'extras' ? 'extras' : 'extras/unknown keys';
        if (!accountMetadataBytes(child, label)) return false;
      }

      let childSchema = null;
      let childArrayElemSchema = null;
      let childArrayElemAllowUri = false;
      if (!inExtras && !isUnknownKey) {
        if (schema === 'root') {
          if (key === 'asset') childSchema = 'asset';
          else if (Object.hasOwn(ROOT_ARRAY_SCHEMAS, key) && Array.isArray(child)) {
            childArrayElemSchema = ROOT_ARRAY_SCHEMAS[key];
            childArrayElemAllowUri = key === 'buffers' || key === 'images';
          }
        } else if (schema === 'mesh' && key === 'primitives' && Array.isArray(child)) {
          childArrayElemSchema = 'primitive';
        } else if (schema === 'material') {
          if (key === 'pbrMetallicRoughness') childSchema = 'pbrMetallicRoughness';
          else if (key === 'normalTexture' || key === 'occlusionTexture' || key === 'emissiveTexture') childSchema = 'textureInfo';
        } else if (schema === 'pbrMetallicRoughness') {
          if (key === 'baseColorTexture' || key === 'metallicRoughnessTexture') childSchema = 'textureInfo';
        } else if (key === 'extensions') {
          childSchema = 'extensionsMap';
        } else if (schema === 'extensionsMap' && Object.hasOwn(KNOWN_OBJECT_KEYS, key)) {
          childSchema = key;
        }
      }

      if (!check(child, depth + 1, inExtras || key === 'extras' || isUnknownKey, nextPath, {
        schema: childSchema,
        arrayElemSchema: childArrayElemSchema,
        arrayElemAllowUri: childArrayElemAllowUri,
      })) return false;
    }
    return true;
  };
  if (!check(doc, 0, false, '', { schema: 'root' })) return structureError || 'glTF has disallowed structure or extensions';

  for (const key of ['buffers', 'bufferViews', 'accessors', 'images', 'samplers', 'textures', 'materials', 'scenes', 'nodes', 'meshes']) {
    if (Object.hasOwn(doc, key) && (!Array.isArray(doc[key]) || !doc[key].every(isObject))) {
      return `glTF ${key} must be an array of objects`;
    }
  }

  // Must-fix 2: require exactly one scene so checker and page loader walk the exact same hierarchy.
  const scenes = doc.scenes ?? [];
  if (scenes.length !== 1) {
    return `found ${scenes.length} scene(s), glTF must declare exactly 1 scene`;
  }
  if (doc.scene !== undefined && doc.scene !== 0) {
    return `glTF scene index ${doc.scene} is out of range (expected 0)`;
  }
  if (!Array.isArray(scenes[0].nodes) || scenes[0].nodes.length < 1) {
    return 'glTF scene 0 must list at least 1 root node';
  }

  const nodes = doc.nodes ?? [];
  if (nodes.length < 1) {
    return 'found 0 nodes in glTF, need at least 1 node';
  }
  if (nodes.length > MAX_NODES) {
    return `found ${nodes.length} nodes in glTF, maximum allowed is ${MAX_NODES}`;
  }

  for (const [i, node] of nodes.entries()) {
    if (node.camera !== undefined) return `found camera reference on node ${i}, this slot allows 0 cameras`;
    if (node.skin !== undefined) return `found skin reference on node ${i}, this slot allows 0 skins`;
    if (node.weights !== undefined) return `found morph weights on node ${i}, this slot allows 0 morph targets`;
    if (node.children !== undefined && !Array.isArray(node.children)) return `glTF node ${i} children must be an array`;
    if (node.mesh !== undefined && !validIndex(node.mesh, doc.meshes ?? [])) return `glTF node ${i} references out-of-range mesh ${node.mesh}`;
  }

  for (const [i, mesh] of (doc.meshes ?? []).entries()) {
    if (mesh.weights !== undefined) return `found morph weights on mesh ${i}, this slot allows 0 morph targets`;
    if (!Array.isArray(mesh.primitives) || mesh.primitives.length === 0) {
      return `glTF mesh ${i} has no primitives`;
    }
    for (const [j, prim] of mesh.primitives.entries()) {
      if (!isObject(prim)) return `glTF mesh ${i} primitive ${j} must be an object`;
      if (prim.targets !== undefined) return `found morph targets on mesh ${i} primitive ${j}, this slot allows 0`;
      if (prim.material !== undefined && !validIndex(prim.material, doc.materials ?? [])) {
        return `glTF mesh ${i} primitive ${j} references out-of-range material ${prim.material}`;
      }
    }
  }

  // Should-fix: validate texture source and sampler index ranges.
  const images = doc.images ?? [];
  const samplers = doc.samplers ?? [];
  const textures = doc.textures ?? [];
  for (const [i, tex] of textures.entries()) {
    if (tex.source !== undefined && !validIndex(tex.source, images)) {
      return `glTF texture ${i} references out-of-range image source ${tex.source} (found ${images.length} image(s))`;
    }
    if (tex.sampler !== undefined && !validIndex(tex.sampler, samplers)) {
      return `glTF texture ${i} references out-of-range sampler ${tex.sampler} (found ${samplers.length} sampler(s))`;
    }
  }

  return null;
}

function validatePbrMaterials(doc) {
  const materials = doc.materials ?? [];
  const textures = doc.textures ?? [];
  const checkTexInfo = (label, field, info) => {
    if (info === undefined) return null;
    if (!isObject(info) || !validIndex(info.index, textures)) {
      return `material '${label}' ${field} references out-of-range texture index ${info?.index ?? 'missing'} (found ${textures.length} texture(s))`;
    }
    return null;
  };

  for (let i = 0; i < materials.length; i++) {
    const mat = materials[i];
    const label = typeof mat.name === 'string' && mat.name.trim() ? mat.name.trim() : `#${i}`;
    if (mat.extensions) {
      for (const ext of Object.keys(mat.extensions)) {
        if (ext === 'KHR_materials_unlit' || ext === 'KHR_materials_pbrSpecularGlossiness') {
          return `material '${label}' is non-PBR (${ext}); pbrMetallicRoughness is required`;
        }
      }
    }
    if (!isObject(mat.pbrMetallicRoughness)) {
      return `material '${label}' is non-PBR (missing pbrMetallicRoughness); every material must be PBR metallic-roughness`;
    }
    const pbr = mat.pbrMetallicRoughness;
    if (pbr.baseColorFactor !== undefined) {
      if (
        !Array.isArray(pbr.baseColorFactor) ||
        pbr.baseColorFactor.length !== 4 ||
        !pbr.baseColorFactor.every((v) => typeof v === 'number' && Number.isFinite(v) && v >= 0 && v <= 1)
      ) {
        return `material '${label}' has invalid baseColorFactor (needs 4 numbers in 0..1)`;
      }
    }
    if (pbr.metallicFactor !== undefined) {
      if (typeof pbr.metallicFactor !== 'number' || !Number.isFinite(pbr.metallicFactor) || pbr.metallicFactor < 0 || pbr.metallicFactor > 1) {
        return `material '${label}' has invalid metallicFactor ${pbr.metallicFactor} (needs 0..1)`;
      }
    }
    if (pbr.roughnessFactor !== undefined) {
      if (typeof pbr.roughnessFactor !== 'number' || !Number.isFinite(pbr.roughnessFactor) || pbr.roughnessFactor < 0 || pbr.roughnessFactor > 1) {
        return `material '${label}' has invalid roughnessFactor ${pbr.roughnessFactor} (needs 0..1)`;
      }
    }
    if (mat.alphaMode !== undefined) {
      if (mat.alphaMode !== 'OPAQUE' && mat.alphaMode !== 'MASK' && mat.alphaMode !== 'BLEND') {
        return `material '${label}' has invalid alphaMode '${mat.alphaMode}' (allowed: OPAQUE, MASK, BLEND)`;
      }
    }
    if (mat.alphaCutoff !== undefined) {
      if (typeof mat.alphaCutoff !== 'number' || !Number.isFinite(mat.alphaCutoff) || mat.alphaCutoff < 0 || mat.alphaCutoff >= 0.99) {
        return `material '${label}' has invalid alphaCutoff ${mat.alphaCutoff} (needs 0..0.99)`;
      }
    }
    const baseAlpha = Array.isArray(pbr.baseColorFactor) ? pbr.baseColorFactor[3] : 1;
    if (baseAlpha < 0.15) {
      return `material '${label}' alpha ${baseAlpha} is too transparent (minimum visible opacity is 0.15)`;
    }
    if (mat.emissiveFactor !== undefined) {
      if (
        !Array.isArray(mat.emissiveFactor) ||
        mat.emissiveFactor.length !== 3 ||
        !mat.emissiveFactor.every((v) => typeof v === 'number' && Number.isFinite(v) && v >= 0 && v <= 1)
      ) {
        return `material '${label}' has invalid emissiveFactor (needs 3 finite numbers in 0..1)`;
      }
    }
    if (mat.doubleSided !== undefined && typeof mat.doubleSided !== 'boolean') {
      return `material '${label}' doubleSided must be a boolean`;
    }
    if (mat.extensions?.KHR_materials_emissive_strength !== undefined) {
      const extObj = mat.extensions.KHR_materials_emissive_strength;
      if (!isObject(extObj)) {
        return `material '${label}' KHR_materials_emissive_strength must be an object`;
      }
      if (extObj.emissiveStrength !== undefined) {
        const es = extObj.emissiveStrength;
        if (typeof es !== 'number' || !Number.isFinite(es) || es < 0 || es > 20) {
          return `material '${label}' emissiveStrength ${es} is out of allowed range 0..20`;
        }
      }
    }
    for (const [field, info] of [
      ['baseColorTexture', pbr.baseColorTexture],
      ['metallicRoughnessTexture', pbr.metallicRoughnessTexture],
      ['normalTexture', mat.normalTexture],
      ['occlusionTexture', mat.occlusionTexture],
      ['emissiveTexture', mat.emissiveTexture],
    ]) {
      const err = checkTexInfo(label, field, info);
      if (err) return err;
    }
  }
  return null;
}

function mat4Identity() {
  return [
    1, 0, 0, 0,
    0, 1, 0, 0,
    0, 0, 1, 0,
    0, 0, 0, 1,
  ];
}

function mat4Multiply(a, b) {
  const out = new Array(16).fill(0);
  for (let col = 0; col < 4; col++) {
    for (let row = 0; row < 4; row++) {
      out[col * 4 + row] =
        a[0 * 4 + row] * b[col * 4 + 0] +
        a[1 * 4 + row] * b[col * 4 + 1] +
        a[2 * 4 + row] * b[col * 4 + 2] +
        a[3 * 4 + row] * b[col * 4 + 3];
    }
  }
  return out;
}

function mat4FromTRS(t = [0, 0, 0], q = [0, 0, 0, 1], s = [1, 1, 1]) {
  const [x, y, z, w] = q;
  const x2 = x + x, y2 = y + y, z2 = z + z;
  const xx = x * x2, xy = x * y2, xz = x * z2;
  const yy = y * y2, yz = y * z2, zz = z * z2;
  const wx = w * x2, wy = w * y2, wz = w * z2;
  const [sx, sy, sz] = s;
  return [
    (1 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0,
    (xy - wz) * sy, (1 - (xx + zz)) * sy, (yz + wx) * sy, 0,
    (xz + wy) * sz, (yz - wx) * sz, (1 - (xx + yy)) * sz, 0,
    t[0], t[1], t[2], 1,
  ];
}

function nodeLocalMatrix(node) {
  const vector = (value, length) => Array.isArray(value) && value.length === length && value.every(Number.isFinite);
  if (Object.hasOwn(node, 'matrix')) {
    if (!vector(node.matrix, 16) || ['translation', 'rotation', 'scale'].some((key) => Object.hasOwn(node, key))) return null;
    const m = node.matrix;
    if (m[3] !== 0 || m[7] !== 0 || m[11] !== 0 || m[15] !== 1) return null;
    // glTF 2.0 §3.7.3.1 requires node.matrix to be TRS-decomposable (mutually orthogonal non-zero columns).
    const l0 = Math.hypot(m[0], m[1], m[2]);
    const l1 = Math.hypot(m[4], m[5], m[6]);
    const l2 = Math.hypot(m[8], m[9], m[10]);
    if (l0 < 1e-4 || l1 < 1e-4 || l2 < 1e-4) return null;
    const d01 = Math.abs(m[0] * m[4] + m[1] * m[5] + m[2] * m[6]) / (l0 * l1);
    const d02 = Math.abs(m[0] * m[8] + m[1] * m[9] + m[2] * m[10]) / (l0 * l2);
    const d12 = Math.abs(m[4] * m[8] + m[5] * m[9] + m[6] * m[10]) / (l1 * l2);
    if (d01 > 1e-4 || d02 > 1e-4 || d12 > 1e-4) return null;
    return m;
  }
  const t = Object.hasOwn(node, 'translation') ? node.translation : [0, 0, 0];
  const r = Object.hasOwn(node, 'rotation') ? node.rotation : [0, 0, 0, 1];
  const s = Object.hasOwn(node, 'scale') ? node.scale : [1, 1, 1];
  if (!vector(t, 3) || !vector(r, 4) || !vector(s, 3) || Math.abs(Math.hypot(...r) - 1) > 1e-4) return null;
  if (Math.abs(s[0]) < 1e-4 || Math.abs(s[1]) < 1e-4 || Math.abs(s[2]) < 1e-4) return null;
  return mat4FromTRS(t, r, s);
}

function transformPoint(m, p) {
  const x = p[0], y = p[1], z = p[2];
  return [
    m[0] * x + m[4] * y + m[8] * z + m[12],
    m[1] * x + m[5] * y + m[9] * z + m[13],
    m[2] * x + m[6] * y + m[10] * z + m[14],
  ];
}

function collectMeshInstances(doc) {
  const nodes = Array.isArray(doc.nodes) ? doc.nodes : [];
  const meshes = Array.isArray(doc.meshes) ? doc.meshes : [];
  const scenes = Array.isArray(doc.scenes) ? doc.scenes : [];
  if (scenes.length !== 1) {
    return { ok: false, reason: `found ${scenes.length} scene(s), glTF must declare exactly 1 scene` };
  }
  const roots = scenes[0].nodes ?? [];
  const visited = new Set();
  const instances = [];
  const seenInstanceKeys = new Set();

  function walk(nodeIdx, parentMat, depth) {
    if (depth > 32) return { ok: false, reason: 'glTF node hierarchy exceeds maximum depth 32' };
    if (!Number.isInteger(nodeIdx) || nodeIdx < 0 || nodeIdx >= nodes.length) {
      return { ok: false, reason: `glTF node index ${nodeIdx} is out of range (0..${nodes.length - 1})` };
    }
    if (visited.has(nodeIdx)) {
      return { ok: false, reason: `glTF node ${nodeIdx} has more than one parent or is in a cycle` };
    }
    visited.add(nodeIdx);
    const node = nodes[nodeIdx];
    const local = nodeLocalMatrix(node);
    if (!local) return { ok: false, reason: 'glTF node transform contains invalid or non-finite numbers' };
    const world = mat4Multiply(parentMat, local);
    if (!world.every(Number.isFinite)) return { ok: false, reason: 'glTF world transform is non-finite' };
    if (Number.isInteger(node.mesh)) {
      if (node.mesh < 0 || node.mesh >= meshes.length) {
        return { ok: false, reason: 'glTF node references out-of-range mesh' };
      }
      // Must-fix 5 / Round 2 fix 3: reject duplicate instancing of the same mesh at the same world transform (1 mm translation weld).
      const matKey = `${node.mesh}:${world.map((v, idx) => Math.round(v * (idx >= 12 ? 1e3 : 1e4))).join(',')}`;
      if (seenInstanceKeys.has(matKey)) {
        return { ok: false, reason: `found duplicate instance of mesh ${node.mesh} at the same world transform` };
      }
      seenInstanceKeys.add(matKey);
      instances.push({ meshIndex: node.mesh, matrix: world });
    }
    for (const childIdx of node.children ?? []) {
      const sub = walk(childIdx, world, depth + 1);
      if (!sub.ok) return sub;
    }
    return { ok: true };
  }

  for (const r of roots) {
    const res = walk(r, mat4Identity(), 0);
    if (!res.ok) return res;
  }

  // Must-fix 2: reject unreachable orphan nodes so scene 0 is the exact graph drawn by the page.
  const unreachable = nodes.length - visited.size;
  if (unreachable > 0) {
    return { ok: false, reason: `found ${unreachable} node(s) unreachable from scene 0, all nodes must be reachable` };
  }
  return { ok: true, instances };
}

function accessorRange(doc, buffers, acc, elementBytes, alignment, vertexAttribute) {
  const view = validIndex(acc.bufferView, doc.bufferViews ?? []) ? doc.bufferViews[acc.bufferView] : null;
  if (!view || !validIndex(view.buffer, buffers) || acc.sparse !== undefined ||
      (acc.normalized !== undefined && typeof acc.normalized !== 'boolean') ||
      (acc.normalized === true && (!vertexAttribute || acc.componentType === 5126))) return null;
  const binChunk = buffers[view.buffer];
  const declaredBufferLen = doc.buffers?.[view.buffer]?.byteLength ?? 0;
  const start = view.byteOffset === undefined ? 0 : view.byteOffset;
  const offset = acc.byteOffset === undefined ? 0 : acc.byteOffset;
  const stride = view.byteStride === undefined ? elementBytes : view.byteStride;
  if (![start, offset, stride, view.byteLength].every(Number.isSafeInteger) ||
      start < 0 || offset < 0 || view.byteLength < 1 ||
      start + view.byteLength > declaredBufferLen ||
      start + view.byteLength > binChunk.length || offset % alignment || (start + offset) % alignment ||
      stride < elementBytes || (view.byteStride !== undefined && (!vertexAttribute || stride % 4 || stride > 252)) ||
      offset + (acc.count - 1) * stride + elementBytes > view.byteLength) return null;
  return { binChunk, baseOffset: start + offset, stride };
}

function readPositionAccessor(doc, buffers, accIdx, maxVerts) {
  const accessors = Array.isArray(doc.accessors) ? doc.accessors : [];
  const acc = Number.isInteger(accIdx) ? accessors[accIdx] : null;
  if (!acc || acc.type !== 'VEC3' || acc.componentType !== 5126 || acc.normalized === true || !Number.isInteger(acc.count) || acc.count < 1) {
    return { ok: false, reason: 'glTF POSITION accessor must be non-empty unnormalized VEC3 FLOAT (componentType 5126)' };
  }
  if (acc.count > maxVerts) {
    return { ok: false, reason: `found ${acc.count} vertices in primitive, maximum allowed is ${maxVerts}` };
  }
  const range = accessorRange(doc, buffers, acc, 12, 4, true);
  if (!range) return { ok: false, reason: 'glTF POSITION accessor has an invalid bufferView range or alignment' };
  const { binChunk, baseOffset, stride } = range;

  const pts = new Array(acc.count);
  const localMin = [Infinity, Infinity, Infinity];
  const localMax = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < acc.count; i++) {
    const off = baseOffset + i * stride;
    const x = binChunk.readFloatLE(off);
    const y = binChunk.readFloatLE(off + 4);
    const z = binChunk.readFloatLE(off + 8);
    if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) {
      return { ok: false, reason: 'glTF vertex coordinate is NaN or non-finite' };
    }
    pts[i] = [x, y, z];
    if (x < localMin[0]) localMin[0] = x;
    if (y < localMin[1]) localMin[1] = y;
    if (z < localMin[2]) localMin[2] = z;
    if (x > localMax[0]) localMax[0] = x;
    if (y > localMax[1]) localMax[1] = y;
    if (z > localMax[2]) localMax[2] = z;
  }

  if (!Array.isArray(acc.min) || acc.min.length !== 3 || !Array.isArray(acc.max) || acc.max.length !== 3) {
    return { ok: false, reason: 'glTF POSITION accessor requires min/max bounds' };
  }
  for (let k = 0; k < 3; k++) {
    if (!Number.isFinite(acc.min[k]) || !Number.isFinite(acc.max[k]) || acc.min[k] > acc.max[k]) {
      return { ok: false, reason: 'glTF POSITION accessor has invalid min/max bounds' };
    }
    if (Math.abs(acc.min[k] - localMin[k]) > 1e-3 || Math.abs(acc.max[k] - localMax[k]) > 1e-3) {
      return { ok: false, reason: `glTF POSITION accessor min/max bounds [${acc.min.join(', ')}]..[${acc.max.join(', ')}] do not match actual vertices` };
    }
  }
  return { ok: true, pts };
}

function validateVertexAttributes(doc, buffers, attributes, vertexCount) {
  // Match component types supported by src/gltf-loader.js (no BYTE 5120 or SHORT 5122).
  const componentBytes = { 5121: 1, 5123: 2, 5125: 4, 5126: 4 };
  const componentCount = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };
  return Object.entries(attributes).every(([semantic, index]) => {
    if (semantic === 'POSITION') return true;
    if (!validIndex(index, doc.accessors ?? [])) return false;
    const accessor = doc.accessors[index];
    const size = Number.isInteger(accessor.componentType) ? componentBytes[accessor.componentType] : null;
    const components = Object.hasOwn(componentCount, accessor.type) ? componentCount[accessor.type] : null;
    if (!size || !components || accessor.count !== vertexCount) return false;
    if (semantic === 'NORMAL' && (accessor.type !== 'VEC3' || accessor.componentType !== 5126 || accessor.normalized === true)) return false;
    if (semantic.startsWith('TEXCOORD_') && (accessor.type !== 'VEC2' || accessor.componentType !== 5126 || accessor.normalized === true)) return false;
    if (semantic === 'TANGENT' && (accessor.type !== 'VEC4' || accessor.componentType !== 5126 || accessor.normalized === true)) return false;
    const range = accessorRange(doc, buffers, accessor, size * components, size, true);
    if (!range) return false;
    // Verify finite floats for float32 attributes so NaN/Infinity never enter WebGL buffers.
    if (accessor.componentType === 5126) {
      const { binChunk, baseOffset, stride } = range;
      for (let i = 0; i < vertexCount; i++) {
        const off = baseOffset + i * stride;
        for (let k = 0; k < components; k++) {
          if (!Number.isFinite(binChunk.readFloatLE(off + k * 4))) return false;
        }
      }
    }
    return true;
  });
}

function readIndexAccessor(doc, buffers, accIdx, vertCount, maxElems) {
  const accessors = Array.isArray(doc.accessors) ? doc.accessors : [];
  const acc = Number.isInteger(accIdx) ? accessors[accIdx] : null;
  if (!acc || acc.type !== 'SCALAR' || !Number.isInteger(acc.count) || acc.count < 3 || acc.count % 3 !== 0) {
    return { ok: false, reason: 'glTF indices accessor must be SCALAR with a positive multiple of 3 indices' };
  }
  if (acc.count > maxElems) {
    return { ok: false, reason: `found ${Math.floor(acc.count / 3)} triangles in primitive, exceeds remaining triangle budget ${Math.floor(maxElems / 3)}` };
  }
  const compSize = acc.componentType === 5121 ? 1 : acc.componentType === 5123 ? 2 : acc.componentType === 5125 ? 4 : 0;
  if (!compSize) return { ok: false, reason: `unsupported index componentType ${acc.componentType}` };
  const range = accessorRange(doc, buffers, acc, compSize, compSize, false);
  if (!range) return { ok: false, reason: 'glTF indices accessor has an invalid bufferView range or alignment' };
  const { binChunk, baseOffset } = range;

  const out = new Uint32Array(acc.count);
  for (let i = 0; i < acc.count; i++) {
    const off = baseOffset + i * compSize;
    const idx = compSize === 1 ? binChunk[off] : compSize === 2 ? binChunk.readUInt16LE(off) : binChunk.readUInt32LE(off);
    if (idx >= vertCount) {
      return { ok: false, reason: `glTF triangle index ${idx} out of vertex range ${vertCount}` };
    }
    out[i] = idx;
  }
  return { ok: true, indices: out };
}

function computeFingerprint(allWorldPoints, bounds, stats) {
  const GRID = 6;
  const bins = new Float64Array(GRID * GRID * GRID);
  const dx = Math.max(1e-4, bounds.max[0] - bounds.min[0]);
  const dy = Math.max(1e-4, bounds.max[1] - bounds.min[1]);
  const dz = Math.max(1e-4, bounds.max[2] - bounds.min[2]);

  for (const p of allWorldPoints) {
    const ix = Math.min(GRID - 1, Math.max(0, Math.floor(((p[0] - bounds.min[0]) / dx) * GRID)));
    const iy = Math.min(GRID - 1, Math.max(0, Math.floor(((p[1] - bounds.min[1]) / dy) * GRID)));
    const iz = Math.min(GRID - 1, Math.max(0, Math.floor(((p[2] - bounds.min[2]) / dz) * GRID)));
    bins[(ix * GRID + iy) * GRID + iz] += 1;
  }
  const total = Math.max(1, allWorldPoints.length);
  const occupancy = Array.from(bins, (v) => Math.round((v / total) * 10000) / 10000);
  const diag = Math.hypot(dx, dy, dz);
  const proportions = [
    Math.round((dx / diag) * 10000) / 10000,
    Math.round((dy / diag) * 10000) / 10000,
    Math.round((dz / diag) * 10000) / 10000,
  ];
  const hash = createHash('sha256')
    .update(JSON.stringify({ occupancy, proportions, parts: stats.parts, materials: stats.materials }))
    .digest('hex');

  return {
    occupancy,
    proportions,
    triangles: stats.triangles,
    parts: stats.parts,
    materials: stats.materials,
    hash,
  };
}

export function geometryDistance(fpA, fpB) {
  if (!fpA || !fpB) return 1;
  let l1 = 0;
  const len = Math.min(fpA.occupancy.length, fpB.occupancy.length);
  for (let i = 0; i < len; i++) {
    l1 += Math.abs(fpA.occupancy[i] - fpB.occupancy[i]);
  }
  const occDist = l1 / 2;
  let propDiff = 0;
  for (let k = 0; k < 3; k++) {
    propDiff += Math.abs((fpA.proportions[k] ?? 0) - (fpB.proportions[k] ?? 0));
  }
  const propDist = propDiff / 2;
  return Math.max(occDist, propDist);
}

function boxesTouchWithin(a, b, tol) {
  return (
    a.max[0] + tol >= b.min[0] && b.max[0] + tol >= a.min[0] &&
    a.max[1] + tol >= b.min[1] && b.max[1] + tol >= a.min[1] &&
    a.max[2] + tol >= b.min[2] && b.max[2] + tol >= a.min[2]
  );
}

function ptTriDistSq(p, a, b, c) {
  const ab0 = b[0] - a[0], ab1 = b[1] - a[1], ab2 = b[2] - a[2];
  const ac0 = c[0] - a[0], ac1 = c[1] - a[1], ac2 = c[2] - a[2];
  const ap0 = p[0] - a[0], ap1 = p[1] - a[1], ap2 = p[2] - a[2];
  const d1 = ab0 * ap0 + ab1 * ap1 + ab2 * ap2;
  const d2 = ac0 * ap0 + ac1 * ap1 + ac2 * ap2;
  if (d1 <= 0 && d2 <= 0) return ap0 * ap0 + ap1 * ap1 + ap2 * ap2;
  const bp0 = p[0] - b[0], bp1 = p[1] - b[1], bp2 = p[2] - b[2];
  const d3 = ab0 * bp0 + ab1 * bp1 + ab2 * bp2;
  const d4 = ac0 * bp0 + ac1 * bp1 + ac2 * bp2;
  if (d3 >= 0 && d4 <= d3) return bp0 * bp0 + bp1 * bp1 + bp2 * bp2;
  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) {
    const v = d1 / (d1 - d3);
    const dx = a[0] + v * ab0 - p[0], dy = a[1] + v * ab1 - p[1], dz = a[2] + v * ab2 - p[2];
    return dx * dx + dy * dy + dz * dz;
  }
  const cp0 = p[0] - c[0], cp1 = p[1] - c[1], cp2 = p[2] - c[2];
  const d5 = ab0 * cp0 + ab1 * cp1 + ab2 * cp2;
  const d6 = ac0 * cp0 + ac1 * cp1 + ac2 * cp2;
  if (d6 >= 0 && d5 <= d6) return cp0 * cp0 + cp1 * cp1 + cp2 * cp2;
  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) {
    const w = d2 / (d2 - d6);
    const dx = a[0] + w * ac0 - p[0], dy = a[1] + w * ac1 - p[1], dz = a[2] + w * ac2 - p[2];
    return dx * dx + dy * dy + dz * dz;
  }
  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0) {
    const w = (d4 - d3) / ((d4 - d3) + (d5 - d6));
    const dx = b[0] + w * (c[0] - b[0]) - p[0], dy = b[1] + w * (c[1] - b[1]) - p[1], dz = b[2] + w * (c[2] - b[2]) - p[2];
    return dx * dx + dy * dy + dz * dz;
  }
  const denom = 1 / (va + vb + vc);
  const v = vb * denom, w = vc * denom;
  const dx = a[0] + ab0 * v + ac0 * w - p[0], dy = a[1] + ab1 * v + ac1 * w - p[1], dz = a[2] + ab2 * v + ac2 * w - p[2];
  return dx * dx + dy * dy + dz * dz;
}

function segIntersectsTri(p0, p1, a, b, c) {
  const dx = p1[0] - p0[0], dy = p1[1] - p0[1], dz = p1[2] - p0[2];
  const e1x = b[0] - a[0], e1y = b[1] - a[1], e1z = b[2] - a[2];
  const e2x = c[0] - a[0], e2y = c[1] - a[1], e2z = c[2] - a[2];
  const px = dy * e2z - dz * e2y, py = dz * e2x - dx * e2z, pz = dx * e2y - dy * e2x;
  const det = e1x * px + e1y * py + e1z * pz;
  if (Math.abs(det) < 1e-12) return false;
  const inv = 1 / det;
  const tx = p0[0] - a[0], ty = p0[1] - a[1], tz = p0[2] - a[2];
  const u = (tx * px + ty * py + tz * pz) * inv;
  if (u < -1e-6 || u > 1 + 1e-6) return false;
  const qx = ty * e1z - tz * e1y, qy = tz * e1x - tx * e1z, qz = tx * e1y - ty * e1x;
  const v = (dx * qx + dy * qy + dz * qz) * inv;
  if (v < -1e-6 || u + v > 1 + 1e-6) return false;
  const t = (e2x * qx + e2y * qy + e2z * qz) * inv;
  return t >= -1e-6 && t <= 1 + 1e-6;
}

function trianglesTouchWithin(ta, tb, tol, tolSq) {
  if (!boxesTouchWithin(ta.box, tb.box, tol)) return false;
  const [a0, a1, a2] = ta.pts;
  const [b0, b1, b2] = tb.pts;
  if (ptTriDistSq(a0, b0, b1, b2) <= tolSq) return true;
  if (ptTriDistSq(a1, b0, b1, b2) <= tolSq) return true;
  if (ptTriDistSq(a2, b0, b1, b2) <= tolSq) return true;
  if (ptTriDistSq(b0, a0, a1, a2) <= tolSq) return true;
  if (ptTriDistSq(b1, a0, a1, a2) <= tolSq) return true;
  if (ptTriDistSq(b2, a0, a1, a2) <= tolSq) return true;
  if (segIntersectsTri(a0, a1, b0, b1, b2) || segIntersectsTri(a1, a2, b0, b1, b2) || segIntersectsTri(a2, a0, b0, b1, b2)) return true;
  if (segIntersectsTri(b0, b1, a0, a1, a2) || segIntersectsTri(b1, b2, a0, a1, a2) || segIntersectsTri(b2, b0, a0, a1, a2)) return true;
  return false;
}

function islandsTouchWithin(islandA, islandB, tol = 0.002) {
  if (!boxesTouchWithin(islandA, islandB, tol)) return false;
  const aTris = islandA.tris.filter((t) => boxesTouchWithin(t.box, islandB, tol));
  const bTris = islandB.tris.filter((t) => boxesTouchWithin(t.box, islandA, tol));
  if (!aTris.length || !bTris.length) return false;
  const tolSq = tol * tol;

  if (aTris.length * bTris.length <= 4000) {
    for (const ta of aTris) {
      for (const tb of bTris) {
        if (trianglesTouchWithin(ta, tb, tol, tolSq)) return true;
      }
    }
    return false;
  }

  // Adaptive spatial hash on bTris to avoid quadratic worst case at both street-part (1 m) and tower (100 m) scale.
  let sumExt = 0;
  for (let i = 0; i < bTris.length; i++) {
    const b = bTris[i].box;
    sumExt += Math.max(b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]);
  }
  const cell = Math.max(0.05, (sumExt / bTris.length) * 2.0);
  const grid = new Map();
  const large = [];
  for (let i = 0; i < bTris.length; i++) {
    const box = bTris[i].box;
    const x0 = Math.floor((box.min[0] - tol) / cell), x1 = Math.floor((box.max[0] + tol) / cell);
    const y0 = Math.floor((box.min[1] - tol) / cell), y1 = Math.floor((box.max[1] + tol) / cell);
    const z0 = Math.floor((box.min[2] - tol) / cell), z1 = Math.floor((box.max[2] + tol) / cell);
    if ((x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1) > 64) {
      large.push(bTris[i]);
      continue;
    }
    for (let x = x0; x <= x1; x++) {
      for (let y = y0; y <= y1; y++) {
        for (let z = z0; z <= z1; z++) {
          const k = `${x},${y},${z}`;
          let arr = grid.get(k);
          if (!arr) { arr = []; grid.set(k, arr); }
          arr.push(i);
        }
      }
    }
  }

  const seenStamp = new Int32Array(bTris.length);
  let stamp = 0;
  for (const ta of aTris) {
    stamp += 1;
    const box = ta.box;
    const x0 = Math.floor((box.min[0] - tol) / cell), x1 = Math.floor((box.max[0] + tol) / cell);
    const y0 = Math.floor((box.min[1] - tol) / cell), y1 = Math.floor((box.max[1] + tol) / cell);
    const z0 = Math.floor((box.min[2] - tol) / cell), z1 = Math.floor((box.max[2] + tol) / cell);
    if ((x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1) > 128) {
      for (let idx = 0; idx < bTris.length; idx++) {
        if (trianglesTouchWithin(ta, bTris[idx], tol, tolSq)) return true;
      }
      continue;
    }
    for (let x = x0; x <= x1; x++) {
      for (let y = y0; y <= y1; y++) {
        for (let z = z0; z <= z1; z++) {
          const arr = grid.get(`${x},${y},${z}`);
          if (!arr) continue;
          for (let m = 0; m < arr.length; m++) {
            const idx = arr[m];
            if (seenStamp[idx] === stamp) continue;
            seenStamp[idx] = stamp;
            if (trianglesTouchWithin(ta, bTris[idx], tol, tolSq)) return true;
          }
        }
      }
    }
    for (const tb of large) {
      if (trianglesTouchWithin(ta, tb, tol, tolSq)) return true;
    }
  }
  return false;
}

// Round 2 fix 2: connectivity judged on welded triangle islands with real 2 mm geometric contact
// (shared/touching vertices or intersecting triangles), never bounding-box overlap.
export function countFloatingIslands(islands, groundPlane, { connectTol = 0.002, partMinOnAxis = null } = {}) {
  if (!groundPlane || !Array.isArray(islands) || islands.length === 0) return 0;
  const axisIdx = groundPlane.axis === 'x' ? 0 : groundPlane.axis === 'z' ? 2 : 1;
  const grounded = new Set();
  const queue = [];
  const supportMin = partMinOnAxis ?? groundPlane.value;

  for (let i = 0; i < islands.length; i++) {
    const isl = islands[i];
    const touchesPlane =
      (isl.min[axisIdx] <= groundPlane.value + connectTol && isl.max[axisIdx] >= groundPlane.value - connectTol) ||
      isl.min[axisIdx] <= supportMin + connectTol;
    if (touchesPlane) {
      grounded.add(i);
      queue.push(i);
    }
  }

  while (queue.length > 0) {
    const cur = queue.shift();
    for (let j = 0; j < islands.length; j++) {
      if (grounded.has(j)) continue;
      if (islandsTouchWithin(islands[cur], islands[j], connectTol)) {
        grounded.add(j);
        queue.push(j);
      }
    }
  }
  return islands.length - grounded.size;
}

function countParallelCoincidentTriangles(triRecords) {
  if (triRecords.length < 2) return { ok: true, coincident: 0 };
  let sumExt = 0;
  for (let i = 0; i < triRecords.length; i++) {
    const b = triRecords[i].box;
    sumExt += Math.max(b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]);
  }
  const cell = Math.max(0.08, (sumExt / triRecords.length) * 1.2);
  const coarseCell = cell * 6.0;
  const grid = new Map();
  const coarseGrid = new Map();
  const huge = [];

  for (let i = 0; i < triRecords.length; i++) {
    const r = triRecords[i];
    const x0 = Math.floor((r.box.min[0] - COINCIDENT_DIST_M) / cell);
    const x1 = Math.floor((r.box.max[0] + COINCIDENT_DIST_M) / cell);
    const y0 = Math.floor((r.box.min[1] - COINCIDENT_DIST_M) / cell);
    const y1 = Math.floor((r.box.max[1] + COINCIDENT_DIST_M) / cell);
    const z0 = Math.floor((r.box.min[2] - COINCIDENT_DIST_M) / cell);
    const z1 = Math.floor((r.box.max[2] + COINCIDENT_DIST_M) / cell);
    if ((x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1) <= 64) {
      for (let x = x0; x <= x1; x++) {
        for (let y = y0; y <= y1; y++) {
          for (let z = z0; z <= z1; z++) {
            const k = `${x},${y},${z}`;
            let arr = grid.get(k);
            if (!arr) { arr = []; grid.set(k, arr); }
            arr.push(i);
          }
        }
      }
      continue;
    }
    const cx0 = Math.floor((r.box.min[0] - COINCIDENT_DIST_M) / coarseCell);
    const cx1 = Math.floor((r.box.max[0] + COINCIDENT_DIST_M) / coarseCell);
    const cy0 = Math.floor((r.box.min[1] - COINCIDENT_DIST_M) / coarseCell);
    const cy1 = Math.floor((r.box.max[1] + COINCIDENT_DIST_M) / coarseCell);
    const cz0 = Math.floor((r.box.min[2] - COINCIDENT_DIST_M) / coarseCell);
    const cz1 = Math.floor((r.box.max[2] + COINCIDENT_DIST_M) / coarseCell);
    if ((cx1 - cx0 + 1) * (cy1 - cy0 + 1) * (cz1 - cz0 + 1) <= 64) {
      for (let x = cx0; x <= cx1; x++) {
        for (let y = cy0; y <= cy1; y++) {
          for (let z = cz0; z <= cz1; z++) {
            const k = `${x},${y},${z}`;
            let arr = coarseGrid.get(k);
            if (!arr) { arr = []; coarseGrid.set(k, arr); }
            arr.push(i);
          }
        }
      }
      continue;
    }
    huge.push(i);
  }

  let coincident = 0;
  let checks = 0;
  const MAX_PAIR_CHECKS = 50_000_000;
  let budgetExceeded = false;

  const testList = (i, ri, list) => {
    if (!list || budgetExceeded) return false;
    const p = ri.centroid;
    for (let m = 0; m < list.length; m++) {
      if (++checks > MAX_PAIR_CHECKS) {
        budgetExceeded = true;
        return false;
      }
      const j = list[m];
      if (j === i) continue;
      const rj = triRecords[j];
      if (
        p[0] < rj.box.min[0] - COINCIDENT_DIST_M || p[0] > rj.box.max[0] + COINCIDENT_DIST_M ||
        p[1] < rj.box.min[1] - COINCIDENT_DIST_M || p[1] > rj.box.max[1] + COINCIDENT_DIST_M ||
        p[2] < rj.box.min[2] - COINCIDENT_DIST_M || p[2] > rj.box.max[2] + COINCIDENT_DIST_M
      ) continue;
      const dot = ri.nx * rj.nx + ri.ny * rj.ny + ri.nz * rj.nz;
      if (Math.abs(dot) < COINCIDENT_NORMAL_DOT) continue;
      const dx = p[0] - rj.a[0], dy = p[1] - rj.a[1], dz = p[2] - rj.a[2];
      const planeDist = Math.abs(dx * rj.nx + dy * rj.ny + dz * rj.nz);
      if (planeDist >= COINCIDENT_DIST_M) continue;
      // Opposite-facing flush contact across DIFFERENT primitives (e.g. a solid sitting on a plinth) is valid;
      // same-primitive reversed-winding shells or offset parallel shells are padding.
      if (dot < 0 && planeDist < 5e-5 && ri.primId !== rj.primId) continue;
      const d20 = dx * rj.ux + dy * rj.uy + dz * rj.uz;
      const d21 = dx * rj.vx + dy * rj.vy + dz * rj.vz;
      const u = (rj.d11 * d20 - rj.d01 * d21) * rj.invDen;
      const v = (rj.d00 * d21 - rj.d01 * d20) * rj.invDen;
      if (u > 0.01 && v > 0.01 && u + v < 0.99) return true;
    }
    return false;
  };

  for (let i = 0; i < triRecords.length; i++) {
    const ri = triRecords[i];
    const p = ri.centroid;
    const k = `${Math.floor(p[0] / cell)},${Math.floor(p[1] / cell)},${Math.floor(p[2] / cell)}`;
    const ck = `${Math.floor(p[0] / coarseCell)},${Math.floor(p[1] / coarseCell)},${Math.floor(p[2] / coarseCell)}`;
    if (testList(i, ri, grid.get(k)) || testList(i, ri, coarseGrid.get(ck)) || testList(i, ri, huge)) {
      coincident += 1;
    }
    if (budgetExceeded) {
      return { ok: false, reason: 'mesh contains too many densely overlapping triangles for deterministic verification' };
    }
  }
  return { ok: true, coincident };
}

// Core shared glTF 2.0 geometry + material + image inspector operating on a parsed doc and decoded buffers.
export function inspectGltfDocument(doc, buffers, limits = {}) {
  if (!doc || typeof doc !== 'object' || Array.isArray(doc) || doc.asset?.version !== '2.0') {
    return { ok: false, reason: `invalid glTF asset.version '${doc?.asset?.version ?? 'missing'}', expected '2.0'` };
  }

  const structErr = checkDocumentStructureAndLimits(doc);
  if (structErr) return { ok: false, reason: structErr };

  const matErr = validatePbrMaterials(doc);
  if (matErr) return { ok: false, reason: matErr };

  const maxTriangles = Math.min(limits.maxTriangles ?? HARD_MAX_TRIANGLES, HARD_MAX_TRIANGLES);
  const maxVertices = Math.min(limits.maxVertices ?? HARD_MAX_VERTICES, HARD_MAX_VERTICES);
  const maxTextures = limits.maxTextures ?? 24;
  const maxTextureDim = limits.maxTextureDim ?? 1024;
  const requireMaterial = limits.requireMaterial ?? true;

  const images = Array.isArray(doc.images) ? doc.images : [];
  const textures = Array.isArray(doc.textures) ? doc.textures : [];
  const bufferViews = Array.isArray(doc.bufferViews) ? doc.bufferViews : [];
  const texCount = Math.max(images.length, textures.length);
  if (texCount > maxTextures) {
    return { ok: false, reason: `found ${texCount} images/textures, maximum allowed is ${maxTextures}` };
  }

  const imageDims = [];
  for (let i = 0; i < images.length; i++) {
    const img = images[i];
    let imgBuf = null;
    let declaredMime = typeof img.mimeType === 'string' ? img.mimeType.toLowerCase() : null;

    if (Object.hasOwn(img, 'uri') && img.uri !== undefined) {
      if (typeof img.uri !== 'string') {
        return { ok: false, reason: `embedded image ${i} uri must be a string` };
      }
      const m = DATA_IMAGE_URI_RE.exec(img.uri);
      if (!m) {
        if (/^data:/i.test(img.uri)) {
          const mimePreview = img.uri.slice(5, img.uri.indexOf(';'));
          return { ok: false, reason: `embedded image ${i} has unsupported data URI type '${mimePreview || 'unknown'}', only image/png or image/jpeg is allowed` };
        }
        return { ok: false, reason: `image ${i} uses an external URI ('${img.uri.slice(0, 60)}'); external URIs are forbidden` };
      }
      const sub = m[1].toLowerCase();
      if (sub !== 'png' && sub !== 'jpeg') {
        return { ok: false, reason: `embedded image ${i} has format image/${sub}, only image/png or image/jpeg is allowed` };
      }
      declaredMime = `image/${sub}`;
      imgBuf = decodeBase64Strict(m[2]);
      if (!imgBuf) {
        return { ok: false, reason: `embedded image ${i} has invalid base64 data` };
      }
    } else if (Number.isInteger(img.bufferView)) {
      if (!validIndex(img.bufferView, bufferViews)) {
        return { ok: false, reason: `embedded image ${i} references out-of-range bufferView ${img.bufferView}` };
      }
      if (declaredMime !== 'image/png' && declaredMime !== 'image/jpeg') {
        return { ok: false, reason: `embedded image ${i} has mimeType '${declaredMime ?? 'missing'}', only image/png or image/jpeg is allowed` };
      }
      const bv = bufferViews[img.bufferView];
      if (!validIndex(bv.buffer, buffers)) {
        return { ok: false, reason: `embedded image ${i} bufferView references invalid buffer` };
      }
      const start = bv.byteOffset ?? 0;
      const end = start + (bv.byteLength ?? 0);
      const buf = buffers[bv.buffer];
      if (![start, bv.byteLength].every(Number.isSafeInteger) || start < 0 || end > buf.length || end <= start) {
        return { ok: false, reason: `embedded image ${i} bufferView range is out of bounds` };
      }
      imgBuf = buf.subarray(start, end);
    } else {
      return { ok: false, reason: `embedded image ${i} must specify a base64 data URI or bufferView` };
    }

    const header = inspectImageHeader(imgBuf);
    if (!header.ok) {
      return { ok: false, reason: `embedded image ${i} invalid: ${header.reason}` };
    }
    if (declaredMime && header.format !== declaredMime) {
      return { ok: false, reason: `embedded image ${i} header is ${header.format} but declared ${declaredMime}` };
    }
    if (header.width > maxTextureDim || header.height > maxTextureDim) {
      return {
        ok: false,
        reason: `embedded image ${i} is ${header.width}x${header.height} px, maximum allowed is ${maxTextureDim} px on a side`,
      };
    }
    imageDims.push({ width: header.width, height: header.height, format: header.format });
  }

  const instRes = collectMeshInstances(doc);
  if (!instRes.ok) return instRes;

  const meshes = Array.isArray(doc.meshes) ? doc.meshes : [];
  let rawTriangles = 0;
  let uniqueTriangles = 0;
  let duplicateTriangles = 0;
  let vertices = 0;
  let degenerateTriangles = 0;
  let surfaceArea = 0;
  let offAxisArea = 0;
  let parts = 0;
  const usedMaterials = new Set();
  const seenTriKeys = new Set();
  const normalBuckets = new Set();
  const minB = [Infinity, Infinity, Infinity];
  const maxB = [-Infinity, -Infinity, -Infinity];
  const partBoxes = [];
  const worldPoints = [];
  const livePointKeys = new Set();
  const accessorBounds = { min: [...minB], max: [...maxB] };
  const triRecords = [];

  // Union-Find over 1 mm welded vertices to extract triangle islands across the whole mesh.
  const weldVertMap = new Map();
  const ufParent = [];
  const ufFind = (x) => {
    while (ufParent[x] !== x) {
      ufParent[x] = ufParent[ufParent[x]];
      x = ufParent[x];
    }
    return x;
  };
  const ufUnion = (a, b) => {
    const ra = ufFind(a);
    const rb = ufFind(b);
    if (ra !== rb) ufParent[ra] = rb;
  };
  const getWeldId = (key) => {
    let id = weldVertMap.get(key);
    if (id === undefined) {
      id = ufParent.length;
      ufParent.push(id);
      weldVertMap.set(key, id);
    }
    return id;
  };

  for (const { meshIndex, matrix } of instRes.instances) {
    const mesh = meshes[meshIndex];
    for (const [primIdx, prim] of (mesh?.primitives ?? []).entries()) {
      const mode = prim.mode ?? 4;
      if (mode !== 4) {
        return { ok: false, reason: `found primitive topology mode ${mode}, expected 4 (TRIANGLES)` };
      }
      if (requireMaterial && !Number.isInteger(prim.material)) {
        return { ok: false, reason: `mesh ${meshIndex} primitive ${primIdx} has no material; PBR metallic-roughness material is required` };
      }
      const posRes = readPositionAccessor(doc, buffers, prim.attributes?.POSITION, maxVertices - vertices);
      if (!posRes.ok) return posRes;
      if (!isObject(prim.attributes) || !validateVertexAttributes(doc, buffers, prim.attributes, posRes.pts.length)) {
        return { ok: false, reason: 'glTF vertex attributes have an invalid bufferView layout or count' };
      }

      const worldPts = posRes.pts.map((p) => transformPoint(matrix, p));
      vertices += worldPts.length;
      if (vertices > maxVertices) {
        return { ok: false, reason: `found ${vertices} vertices, maximum allowed is ${maxVertices}` };
      }

      for (const point of worldPts) {
        if (!point.every(Number.isFinite)) return { ok: false, reason: 'glTF world vertex is non-finite' };
        for (let k = 0; k < 3; k++) {
          accessorBounds.min[k] = Math.min(accessorBounds.min[k], point[k]);
          accessorBounds.max[k] = Math.max(accessorBounds.max[k], point[k]);
        }
      }

      let idxs;
      if (prim.indices !== undefined) {
        const idxRes = readIndexAccessor(doc, buffers, prim.indices, worldPts.length, (maxTriangles - rawTriangles) * 3);
        if (!idxRes.ok) return idxRes;
        idxs = idxRes.indices;
      } else {
        idxs = Uint32Array.from({ length: worldPts.length }, (_, i) => i);
      }

      if (idxs.length < 3 || idxs.length % 3 !== 0) {
        return { ok: false, reason: 'glTF triangle primitive requires complete triangles' };
      }
      const primTris = idxs.length / 3;
      if (rawTriangles + primTris > maxTriangles) {
        return { ok: false, reason: `found ${rawTriangles + primTris} triangles, maximum allowed is ${maxTriangles}` };
      }

      const liveIndices = new Set();
      const pointKeys = worldPts.map((point) => `${Math.round(point[0] * 1e4)},${Math.round(point[1] * 1e4)},${Math.round(point[2] * 1e4)}`);
      // Round 2 fix 3: weld vertices at 1 mm resolution for triangle deduplication and island extraction.
      const weldKeys1mm = worldPts.map((point) => `${Math.round(point[0] * 1e3)},${Math.round(point[1] * 1e3)},${Math.round(point[2] * 1e3)}`);

      for (let i = 0; i < idxs.length; i += 3) {
        const i0 = idxs[i];
        const i1 = idxs[i + 1];
        const i2 = idxs[i + 2];
        const a = worldPts[i0];
        const b = worldPts[i1];
        const c = worldPts[i2];
        const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
        const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
        const cx = uy * vz - uz * vy;
        const cy = uz * vx - ux * vz;
        const cz = ux * vy - uy * vx;
        const crossLen = Math.hypot(cx, cy, cz);
        const area = 0.5 * crossLen;
        rawTriangles += 1;
        if (!Number.isFinite(area)) return { ok: false, reason: 'glTF triangle area is non-finite' };
        if (area < 1e-8) {
          degenerateTriangles += 1;
          continue;
        }

        // Round 2 fix 3: count each triangle once by its 1 mm welded 3D vertex keys.
        const ka = weldKeys1mm[i0];
        const kb = weldKeys1mm[i1];
        const kc = weldKeys1mm[i2];
        const triKey = ka <= kb
          ? (kb <= kc ? `${ka}|${kb}|${kc}` : (ka <= kc ? `${ka}|${kc}|${kb}` : `${kc}|${ka}|${kb}`))
          : (ka <= kc ? `${kb}|${ka}|${kc}` : (kb <= kc ? `${kb}|${kc}|${ka}` : `${kc}|${kb}|${ka}`));
        if (seenTriKeys.has(triKey)) {
          duplicateTriangles += 1;
          continue;
        }
        seenTriKeys.add(triKey);
        uniqueTriangles += 1;

        const nx = cx / crossLen;
        const ny = cy / crossLen;
        const nz = cz / crossLen;
        if (Math.max(Math.abs(nx), Math.abs(ny), Math.abs(nz)) < OFF_AXIS_COS_5_DEG) {
          offAxisArea += area;
        }
        normalBuckets.add(`${Math.round(nx * 12)},${Math.round(ny * 12)},${Math.round(nz * 12)}`);

        const centroid = [(a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3, (a[2] + b[2] + c[2]) / 3];
        const triBox = {
          min: [Math.min(a[0], b[0], c[0]), Math.min(a[1], b[1], c[1]), Math.min(a[2], b[2], c[2])],
          max: [Math.max(a[0], b[0], c[0]), Math.max(a[1], b[1], c[1]), Math.max(a[2], b[2], c[2])],
        };
        const d00 = ux * ux + uy * uy + uz * uz;
        const d01 = ux * vx + uy * vy + uz * vz;
        const d11 = vx * vx + vy * vy + vz * vz;
        const denom = d00 * d11 - d01 * d01;
        const invDen = denom > 1e-18 ? 1 / denom : 0;

        if (!limits.fastContext) {
          const va = getWeldId(ka);
          const vb = getWeldId(kb);
          const vc = getWeldId(kc);
          ufUnion(va, vb);
          ufUnion(vb, vc);

          triRecords.push({
            a,
            pts: [a, b, c],
            ux, uy, uz,
            vx, vy, vz,
            nx, ny, nz,
            centroid,
            box: triBox,
            d00, d01, d11, invDen,
            weldRoot: va,
            primId: parts,
          });
        }

        liveIndices.add(i0);
        liveIndices.add(i1);
        liveIndices.add(i2);
        surfaceArea += area;
      }

      if (liveIndices.size === 0) continue;
      const pMin = [Infinity, Infinity, Infinity];
      const pMax = [-Infinity, -Infinity, -Infinity];
      for (const index of liveIndices) {
        const point = worldPts[index];
        if (!livePointKeys.has(pointKeys[index])) {
          livePointKeys.add(pointKeys[index]);
          worldPoints.push(point);
        }
        for (let k = 0; k < 3; k++) {
          pMin[k] = Math.min(pMin[k], point[k]);
          pMax[k] = Math.max(pMax[k], point[k]);
          minB[k] = Math.min(minB[k], point[k]);
          maxB[k] = Math.max(maxB[k], point[k]);
        }
      }
      parts += 1;
      if (Number.isInteger(prim.material)) usedMaterials.add(prim.material);
      partBoxes.push({ min: pMin, max: pMax });
    }
  }

  if (uniqueTriangles < 1 || worldPoints.length < 3) {
    return { ok: false, reason: 'found 0 valid mesh triangles, part must contain geometry' };
  }

  const degenerateRatio = degenerateTriangles / Math.max(1, rawTriangles);
  if (limits.maxDegenerateRatio !== undefined && degenerateRatio > limits.maxDegenerateRatio) {
    return {
      ok: false,
      reason: `found ${degenerateTriangles} degenerate triangles (${(degenerateRatio * 100).toFixed(2)}% of ${rawTriangles}), limit is at most ${(limits.maxDegenerateRatio * 100).toFixed(2)}%`,
    };
  }

  const duplicateRatio = duplicateTriangles / Math.max(1, rawTriangles);
  if (duplicateRatio > MAX_DUPLICATE_TRI_RATIO) {
    return {
      ok: false,
      reason: `found ${duplicateTriangles} duplicate triangles (${(duplicateRatio * 100).toFixed(2)}% of ${rawTriangles}), limit is at most ${(MAX_DUPLICATE_TRI_RATIO * 100).toFixed(2)}%`,
    };
  }

  let coincidentTriangles = 0;
  let islands = [];
  if (!limits.fastContext) {
    // Round 2 fix 3: reject parallel coincident surfaces closer than 1 mm (e.g. concentric shells 0.2 mm apart).
    const coinRes = countParallelCoincidentTriangles(triRecords);
    if (!coinRes.ok) return { ok: false, reason: coinRes.reason };
    coincidentTriangles = coinRes.coincident;
    const coincidentRatio = coincidentTriangles / Math.max(1, uniqueTriangles);
    if (coincidentRatio > MAX_COINCIDENT_SURFACE_RATIO) {
      return {
        ok: false,
        reason: `found ${coincidentTriangles} triangles on parallel coincident surfaces closer than 1 mm (${(coincidentRatio * 100).toFixed(2)}% of ${uniqueTriangles}), limit is at most ${(MAX_COINCIDENT_SURFACE_RATIO * 100).toFixed(2)}%`,
      };
    }

    // Build welded triangle islands for real 2 mm geometric connectivity checks.
    const islandMap = new Map();
    for (const tri of triRecords) {
      const root = ufFind(tri.weldRoot);
      let isl = islandMap.get(root);
      if (!isl) {
        isl = { tris: [], min: [Infinity, Infinity, Infinity], max: [-Infinity, -Infinity, -Infinity] };
        islandMap.set(root, isl);
      }
      isl.tris.push({ pts: tri.pts, box: tri.box });
      for (let k = 0; k < 3; k++) {
        if (tri.box.min[k] < isl.min[k]) isl.min[k] = tri.box.min[k];
        if (tri.box.max[k] > isl.max[k]) isl.max[k] = tri.box.max[k];
      }
    }
    islands = [...islandMap.values()];
  }

  // Round 2 fix 1: compute off-axis share and distinct normals across all unique valid triangles
  // (no AABB occlusion filter so honest domes/urns inside open frames are not falsely rejected).
  const offAxisAreaShare = surfaceArea > 0 ? offAxisArea / surfaceArea : 0;
  const distinctNormals = normalBuckets.size;

  const extent = [maxB[0] - minB[0], maxB[1] - minB[1], maxB[2] - minB[2]];
  const bounds = { min: minB, max: maxB, extent };
  const materialCount = usedMaterials.size;
  const fingerprint = computeFingerprint(worldPoints, bounds, {
    triangles: uniqueTriangles,
    parts,
    materials: materialCount,
  });

  return {
    ok: true,
    triangles: uniqueTriangles,
    rawTriangles,
    duplicateTriangles,
    coincidentTriangles,
    vertices,
    parts,
    materials: materialCount,
    textures: texCount,
    images: imageDims,
    degenerateTriangles,
    degenerateRatio: Math.round(degenerateRatio * 100000) / 100000,
    surfaceArea,
    visibleSurfaceArea: surfaceArea,
    offAxisAreaShare: Math.round(offAxisAreaShare * 10000) / 10000,
    distinctNormals,
    accessorBounds,
    bounds,
    partBoxes,
    islands,
    worldPoints,
    fingerprint,
  };
}

// Parse a UTF-8 embedded glTF 2.0 JSON file (strict duplicate-key check; base64 data URIs only).
export function inspectGltfGeometry(gltfInput, limits = {}) {
  let rawText;
  if (Buffer.isBuffer(gltfInput)) {
    if (gltfInput.length === 0 || gltfInput.length > MAX_GLTF_BYTES) {
      return { ok: false, reason: `glTF size ${gltfInput.length} bytes is outside allowed range 1..${MAX_GLTF_BYTES}` };
    }
    try {
      rawText = utf8.decode(gltfInput);
    } catch {
      return { ok: false, reason: 'part.gltf is not valid UTF-8 text' };
    }
  } else if (typeof gltfInput === 'string') {
    const byteLen = Buffer.byteLength(gltfInput, 'utf8');
    if (byteLen === 0 || byteLen > MAX_GLTF_BYTES) {
      return { ok: false, reason: `glTF size ${byteLen} bytes is outside allowed range 1..${MAX_GLTF_BYTES}` };
    }
    rawText = gltfInput;
  } else {
    return { ok: false, reason: 'part.gltf input is missing' };
  }

  let doc;
  try {
    doc = parseStrictJson(rawText, { maxDepth: 64, maxLength: MAX_GLTF_BYTES, unsignedIntegers: false });
  } catch (err) {
    return { ok: false, reason: `part.gltf is not valid JSON (${err.message})` };
  }
  if (!isObject(doc) || doc.asset?.version !== '2.0') {
    return { ok: false, reason: `invalid glTF asset.version '${doc?.asset?.version ?? 'missing'}', expected '2.0'` };
  }

  if (!Array.isArray(doc.buffers) || doc.buffers.length < 1) {
    return { ok: false, reason: 'found 0 buffers in part.gltf, need at least 1 embedded base64 buffer' };
  }

  const buffers = [];
  for (let i = 0; i < doc.buffers.length; i++) {
    const b = doc.buffers[i];
    if (!isObject(b) || !Number.isSafeInteger(b.byteLength) || b.byteLength < 1) {
      return { ok: false, reason: `buffer ${i} has invalid byteLength` };
    }
    if (typeof b.uri !== 'string' || !b.uri.length) {
      return { ok: false, reason: `buffer ${i} is missing an embedded base64 data URI` };
    }
    const m = DATA_BUFFER_URI_RE.exec(b.uri);
    if (!m) {
      return { ok: false, reason: `buffer ${i} uses disallowed or external URI ('${b.uri.slice(0, 60)}'); embedded base64 data URI required` };
    }
    const decoded = decodeBase64Strict(m[1]);
    if (!decoded) {
      return { ok: false, reason: `buffer ${i} contains invalid base64 payload` };
    }
    if (decoded.length !== b.byteLength) {
      return { ok: false, reason: `buffer ${i} decoded to ${decoded.length} bytes, declared byteLength is ${b.byteLength}` };
    }
    buffers.push(decoded);
  }

  return inspectGltfDocument(doc, buffers, limits);
}

// Parse a binary glTF 2.0 (.glb) buffer through the exact same core geometry inspector.
export function inspectGlbGeometry(buf, limits = {}) {
  if (!Buffer.isBuffer(buf) || buf.length < 20) {
    return { ok: false, reason: 'GLB buffer is empty or truncated' };
  }
  const magic = buf.readUInt32LE(0);
  const version = buf.readUInt32LE(4);
  const declaredLen = buf.readUInt32LE(8);
  if (buf.length > MAX_GLB_BYTES) return { ok: false, reason: `GLB size ${buf.length} exceeds ${MAX_GLB_BYTES} byte hard ceiling` };
  if (magic !== GLB_MAGIC || version !== 2) {
    return { ok: false, reason: 'file is not a valid glTF 2.0 binary (GLB)' };
  }
  if (declaredLen !== buf.length) {
    return { ok: false, reason: `GLB header length ${declaredLen} does not match file size ${buf.length}` };
  }

  const jsonLen = buf.readUInt32LE(12);
  const jsonType = buf.readUInt32LE(16);
  if (jsonType !== CHUNK_JSON || jsonLen < 2 || jsonLen % 4 !== 0 || jsonLen > MAX_JSON_CHUNK || 20 + jsonLen > buf.length) {
    return { ok: false, reason: 'GLB JSON chunk is missing, malformed, or oversized' };
  }
  let doc;
  try {
    doc = parseStrictJson(utf8.decode(buf.subarray(20, 20 + jsonLen)), { maxDepth: 64, maxLength: MAX_JSON_CHUNK, unsignedIntegers: false });
  } catch (err) {
    return { ok: false, reason: `GLB JSON chunk could not be parsed (${err.message})` };
  }
  let binChunk = Buffer.alloc(0);
  const binOffset = 20 + jsonLen;
  if (binOffset < buf.length) {
    if (binOffset + 8 > buf.length) return { ok: false, reason: 'truncated GLB BIN chunk header' };
    const binLen = buf.readUInt32LE(binOffset);
    const binType = buf.readUInt32LE(binOffset + 4);
    if (binType !== CHUNK_BIN || binLen % 4 !== 0 || binOffset + 8 + binLen !== buf.length) {
      return { ok: false, reason: 'malformed GLB BIN chunk' };
    }
    binChunk = buf.subarray(binOffset + 8, binOffset + 8 + binLen);
  }
  const embeddedBuffer = doc.buffers?.[0];
  if (doc.buffers?.length !== 1 || !Number.isSafeInteger(embeddedBuffer?.byteLength) ||
      embeddedBuffer.byteLength < 1 || embeddedBuffer.byteLength > binChunk.length) {
    return { ok: false, reason: 'GLB must have one buffer matching its BIN chunk' };
  }
  for (const b of doc.buffers ?? []) {
    if (b && Object.hasOwn(b, 'uri') && b.uri !== undefined) {
      return { ok: false, reason: 'GLB must not reference external or URI-encoded buffers' };
    }
  }
  for (const img of doc.images ?? []) {
    if (img && Object.hasOwn(img, 'uri') && img.uri !== undefined) {
      return { ok: false, reason: 'GLB must not reference external or URI-encoded images' };
    }
  }
  return inspectGltfDocument(doc, [binChunk.subarray(0, embeddedBuffer.byteLength)], limits);
}

// Losslessly convert a self-contained GLB 2.0 binary into an embedded UTF-8 glTF 2.0 JSON string.
export function glbToEmbeddedGltf(buf) {
  if (!Buffer.isBuffer(buf) || buf.length < 20 || buf.readUInt32LE(0) !== GLB_MAGIC || buf.readUInt32LE(4) !== 2) {
    throw new Error('input is not a valid glTF 2.0 binary (GLB)');
  }
  const jsonLen = buf.readUInt32LE(12);
  if (buf.readUInt32LE(16) !== CHUNK_JSON || 20 + jsonLen > buf.length) {
    throw new Error('GLB JSON chunk is malformed');
  }
  const doc = JSON.parse(utf8.decode(buf.subarray(20, 20 + jsonLen)));
  const binOffset = 20 + jsonLen;
  let binChunk = Buffer.alloc(0);
  if (binOffset + 8 <= buf.length && buf.readUInt32LE(binOffset + 4) === CHUNK_BIN) {
    const binLen = buf.readUInt32LE(binOffset);
    binChunk = buf.subarray(binOffset + 8, binOffset + 8 + binLen);
  }
  if (Array.isArray(doc.buffers) && doc.buffers.length === 1) {
    const exactLen = doc.buffers[0].byteLength;
    const raw = binChunk.subarray(0, exactLen);
    doc.buffers[0] = {
      byteLength: exactLen,
      uri: `data:application/octet-stream;base64,${raw.toString('base64')}`,
    };
  }
  return `${JSON.stringify(doc)}\n`;
}

// Helper to build synthetic embedded glTF 2.0 JSON strings (boxes, cylinders, domes, or adversarial cases) for tests.
export function buildSyntheticGltf(shapes, opts = {}) {
  const accessors = [];
  const bufferViews = [];
  const binParts = [];
  const primitives = [];
  const materialIds = new Set();
  let byteOffset = 0;

  function pushBin(buf) {
    const pad = (4 - (buf.length % 4)) % 4;
    const padded = pad ? Buffer.concat([buf, Buffer.alloc(pad)]) : buf;
    const viewIndex = bufferViews.length;
    bufferViews.push({ buffer: 0, byteOffset, byteLength: buf.length });
    binParts.push(padded);
    byteOffset += padded.length;
    return viewIndex;
  }

  for (let sIdx = 0; sIdx < shapes.length; sIdx++) {
    const shape = shapes[sIdx];
    const verts = [];
    const tris = [];

    if (shape.kind === 'cylinder') {
      const [cx, cy, cz] = shape.center;
      const r1 = shape.radiusBottom ?? shape.radius ?? 0.12;
      const r2 = shape.radiusTop ?? r1;
      const h = shape.height ?? 0.6;
      const segs = Math.max(6, shape.segments ?? 16);
      const rings = Math.max(1, shape.rings ?? 4);
      const y0 = cy - h / 2;

      for (let j = 0; j <= rings; j++) {
        const v = j / rings;
        const r = r1 + (r2 - r1) * v;
        const y = y0 + h * v;
        for (let i = 0; i <= segs; i++) {
          const ang = (i / segs) * Math.PI * 2;
          verts.push([cx + Math.cos(ang) * r, y, cz + Math.sin(ang) * r]);
        }
      }
      const stride = segs + 1;
      for (let j = 0; j < rings; j++) {
        for (let i = 0; i < segs; i++) {
          const a = j * stride + i;
          const b = a + 1;
          const c = a + stride + 1;
          const d = a + stride;
          tris.push(a, c, b, a, d, c);
        }
      }
      const botCenter = verts.length;
      verts.push([cx, y0, cz]);
      const topCenter = verts.length;
      verts.push([cx, y0 + h, cz]);
      for (let i = 0; i < segs; i++) {
        tris.push(botCenter, i, i + 1);
        const t0 = rings * stride + i;
        tris.push(topCenter, t0 + 1, t0);
      }
    } else if (shape.kind === 'sphere') {
      const [cx, cy, cz] = shape.center;
      const rx = shape.rx ?? shape.radius ?? 0.2;
      const ry = shape.ry ?? shape.radius ?? 0.2;
      const rz = shape.rz ?? shape.radius ?? 0.2;
      const uSegs = Math.max(8, shape.uSegments ?? 18);
      const vSegs = Math.max(6, shape.vSegments ?? 12);
      for (let j = 0; j <= vSegs; j++) {
        const phi = (j / vSegs) * Math.PI;
        const sinP = Math.sin(phi);
        const cosP = Math.cos(phi);
        for (let i = 0; i <= uSegs; i++) {
          const theta = (i / uSegs) * Math.PI * 2;
          verts.push([
            cx + rx * sinP * Math.cos(theta),
            cy + ry * cosP,
            cz + rz * sinP * Math.sin(theta),
          ]);
        }
      }
      const stride = uSegs + 1;
      for (let j = 0; j < vSegs; j++) {
        for (let i = 0; i < uSegs; i++) {
          const a = j * stride + i;
          const b = a + 1;
          const c = a + stride + 1;
          const d = a + stride;
          if (j > 0) tris.push(a, b, c);
          if (j < vSegs - 1) tris.push(a, c, d);
        }
      }
    } else {
      const [x0, y0, z0] = shape.min;
      const [x1, y1, z1] = shape.max;
      const sub = Math.max(1, shape.subdivisions ?? 1);
      const addGridFace = (origin, du, dv, nu, nv) => {
        const start = verts.length;
        for (let j = 0; j <= nv; j++) {
          for (let i = 0; i <= nu; i++) {
            const u = i / nu;
            const v = j / nv;
            verts.push([
              origin[0] + du[0] * u + dv[0] * v,
              origin[1] + du[1] * u + dv[1] * v,
              origin[2] + du[2] * u + dv[2] * v,
            ]);
          }
        }
        const stride = nu + 1;
        for (let j = 0; j < nv; j++) {
          for (let i = 0; i < nu; i++) {
            const a = start + j * stride + i;
            const b = a + 1;
            const c = a + stride + 1;
            const d = a + stride;
            tris.push(a, b, c, a, c, d);
          }
        }
      };
      const dx = x1 - x0, dy = y1 - y0, dz = z1 - z0;
      addGridFace([x0, y0, z1], [dx, 0, 0], [0, dy, 0], sub, sub);
      addGridFace([x1, y0, z0], [-dx, 0, 0], [0, dy, 0], sub, sub);
      addGridFace([x1, y0, z1], [0, 0, -dz], [0, dy, 0], sub, sub);
      addGridFace([x0, y0, z0], [0, 0, dz], [0, dy, 0], sub, sub);
      addGridFace([x0, y1, z1], [dx, 0, 0], [0, 0, -dz], sub, sub);
      addGridFace([x0, y0, z0], [dx, 0, 0], [0, 0, dz], sub, sub);
    }

    if (opts.degenerateRatio && opts.degenerateRatio > 0 && sIdx === 0) {
      const count = Math.ceil((tris.length / 3) * opts.degenerateRatio);
      for (let k = 0; k < count; k++) tris.push(0, 0, 0);
    }
    if (opts.injectNaN && sIdx === 0) {
      verts[0] = [Number.NaN, verts[0][1], verts[0][2]];
    }

    const posBuf = Buffer.alloc(verts.length * 12);
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < verts.length; i++) {
      const [vx, vy, vz] = verts[i];
      posBuf.writeFloatLE(vx, i * 12);
      posBuf.writeFloatLE(vy, i * 12 + 4);
      posBuf.writeFloatLE(vz, i * 12 + 8);
      if (vx < min[0]) min[0] = vx;
      if (vy < min[1]) min[1] = vy;
      if (vz < min[2]) min[2] = vz;
      if (vx > max[0]) max[0] = vx;
      if (vy > max[1]) max[1] = vy;
      if (vz > max[2]) max[2] = vz;
    }

    const idxBuf = Buffer.alloc(tris.length * 4);
    for (let i = 0; i < tris.length; i++) idxBuf.writeUInt32LE(tris[i], i * 4);

    const posView = pushBin(posBuf);
    const idxView = pushBin(idxBuf);

    const posAccIdx = accessors.length;
    accessors.push({
      bufferView: posView,
      componentType: 5126,
      count: verts.length,
      type: 'VEC3',
      min: opts.spoofBounds ? opts.spoofBounds.slice(0, 3) : min.map((n) => (Number.isFinite(n) ? n : 0)),
      max: opts.spoofBounds ? opts.spoofBounds.slice(3, 6) : max.map((n) => (Number.isFinite(n) ? n : 0)),
    });
    const idxAccIdx = accessors.length;
    accessors.push({
      bufferView: idxView,
      componentType: 5125,
      count: tris.length,
      type: 'SCALAR',
    });

    const mat = shape.material ?? 0;
    materialIds.add(mat);
    const prim = {
      attributes: { POSITION: posAccIdx },
      indices: idxAccIdx,
      mode: 4,
    };
    if (!opts.omitMaterial) prim.material = mat;
    primitives.push(prim);
  }

  const maxMat = Math.max(0, ...materialIds);
  const materials = Array.from({ length: maxMat + 1 }, (_, i) => {
    if (opts.nonPbrMaterial && i === 0) {
      return { name: `non_pbr_${i}`, alphaMode: 'OPAQUE' };
    }
    return {
      name: `mat_${i}`,
      pbrMetallicRoughness: {
        baseColorFactor: i % 2 === 0 ? [0.18, 0.19, 0.21, 1] : [0.58, 0.44, 0.34, 1],
        metallicFactor: i % 2 === 0 ? 0.6 : 0.05,
        roughnessFactor: i % 2 === 0 ? 0.45 : 0.78,
      },
    };
  });

  const binChunk = Buffer.concat(binParts);
  const gltf = {
    asset: { version: '2.0', generator: 'orchard-parts-synthetic' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ name: 'part', primitives }],
    materials,
    accessors,
    bufferViews,
    buffers: [
      opts.injectExternalUri
        ? { byteLength: binChunk.length, uri: 'https://example.invalid/bad.bin' }
        : { byteLength: binChunk.length, uri: `data:application/octet-stream;base64,${binChunk.toString('base64')}` },
    ],
  };

  if (opts.extraExtension) gltf.extensionsUsed = [opts.extraExtension];
  if (opts.addCamera) gltf.cameras = [{ type: 'perspective', perspective: { yfov: 0.7, znear: 0.01 } }];
  if (opts.addLight) {
    gltf.extensionsUsed = [...(gltf.extensionsUsed ?? []), 'KHR_lights_punctual'];
    gltf.extensions = { KHR_lights_punctual: { lights: [{ type: 'point' }] } };
  }
  if (opts.addSkin) gltf.skins = [{ joints: [0] }];
  if (opts.addAnimation) gltf.animations = [{ channels: [], samplers: [] }];
  if (opts.images) gltf.images = opts.images;

  return `${JSON.stringify(gltf)}\n`;
}

export function buildSyntheticGlb(shapes, opts = {}) {
  const gltf = JSON.parse(buildSyntheticGltf(shapes, opts));
  const uri = gltf.buffers[0].uri;
  let binChunk;
  if (opts.injectExternalUri) {
    binChunk = Buffer.alloc(gltf.buffers[0].byteLength);
  } else {
    const b64 = uri.split(',')[1];
    binChunk = Buffer.from(b64, 'base64');
    delete gltf.buffers[0].uri;
  }
  const binPad = (4 - (binChunk.length % 4)) % 4;
  if (binPad) binChunk = Buffer.concat([binChunk, Buffer.alloc(binPad)]);

  let jsonBuf = Buffer.from(JSON.stringify(gltf), 'utf8');
  const jsonPad = (4 - (jsonBuf.length % 4)) % 4;
  if (jsonPad) jsonBuf = Buffer.concat([jsonBuf, Buffer.alloc(jsonPad, 0x20)]);

  const totalLen = 12 + 8 + jsonBuf.length + 8 + binChunk.length;
  const header = Buffer.alloc(12);
  header.writeUInt32LE(GLB_MAGIC, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(totalLen, 8);

  const jsonHdr = Buffer.alloc(8);
  jsonHdr.writeUInt32LE(jsonBuf.length, 0);
  jsonHdr.writeUInt32LE(CHUNK_JSON, 4);

  const binHdr = Buffer.alloc(8);
  binHdr.writeUInt32LE(binChunk.length, 0);
  binHdr.writeUInt32LE(CHUNK_BIN, 4);

  return Buffer.concat([header, jsonHdr, jsonBuf, binHdr, binChunk]);
}
