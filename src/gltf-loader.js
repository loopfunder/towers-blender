// Lightweight offline glTF 2.0 (embedded JSON and binary GLB) loader for Three.js.
// Enforces the exact same single-scene and unnormalized float32 POSITION rules as tools/desk-check/lib/glb-geometry.mjs.
// Pieces are contributor files: nothing is built until the document has passed src/gltf-policy.js
// (no outside fetches, every index and accessor in range, no node cycles, fixed size caps).
// Geometry is built synchronously; embedded PBR textures are attached and released on demand.
import * as THREE from '../vendor/three.mjs';
import { fitTextureSize, textureBytes } from './gpu-budget.js';
import { GLTF_LIMITS, GltfPolicyError, parseAndCheckGltfText, readGlbChunks, validateGltfDocument } from './gltf-policy.js';

// Class used for piece textures. A viewer may swap in another one (see setTextureClass).
let TextureClass = THREE.CanvasTexture;
export function setTextureClass(cls) {
  if (typeof cls === 'function') TextureClass = cls;
}

// three.js wrap modes, by value: not every vendored build exports the names
const WRAP_REPEAT = 1000;
const WRAP_CLAMP = 1001;
const DATA_URI_RE = /^data:[^;,]+;base64,([A-Za-z0-9+/=]+)$/;

function decodeBase64ToUint8(b64) {
  if (typeof Buffer !== 'undefined') {
    const buf = Buffer.from(b64, 'base64');
    return new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
  }
  const binStr = atob(b64);
  const out = new Uint8Array(binStr.length);
  for (let i = 0; i < binStr.length; i++) out[i] = binStr.charCodeAt(i);
  return out;
}

function readAccessorArray(doc, buffers, accIdx, { requireFloat = false } = {}) {
  const acc = doc.accessors[accIdx];
  if (requireFloat && (acc.componentType !== 5126 || acc.normalized === true)) {
    throw new Error(`POSITION accessor must be unnormalized float32 (got componentType ${acc.componentType})`);
  }
  const bv = doc.bufferViews[acc.bufferView];
  const binBytes = buffers[bv.buffer ?? 0];
  const byteOffset = (bv.byteOffset ?? 0) + (acc.byteOffset ?? 0);
  const compPerElem = acc.type === 'SCALAR' ? 1 : acc.type === 'VEC2' ? 2 : acc.type === 'VEC3' ? 3 : 4;
  const total = acc.count * compPerElem;
  const view = new DataView(binBytes.buffer, binBytes.byteOffset + byteOffset, bv.byteLength - (acc.byteOffset ?? 0));

  if (acc.componentType === 5126) {
    const out = new Float32Array(total);
    const stride = bv.byteStride ?? compPerElem * 4;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < compPerElem; c++) out[i * compPerElem + c] = view.getFloat32(i * stride + c * 4, true);
    }
    return out;
  }
  if (acc.componentType === 5123) {
    const out = new Uint16Array(total);
    const stride = bv.byteStride ?? compPerElem * 2;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < compPerElem; c++) out[i * compPerElem + c] = view.getUint16(i * stride + c * 2, true);
    }
    return out;
  }
  if (acc.componentType === 5125) {
    const out = new Uint32Array(total);
    for (let i = 0; i < total; i++) out[i] = view.getUint32(i * 4, true);
    return out;
  }
  if (acc.componentType === 5121) {
    const out = new Uint8Array(total);
    for (let i = 0; i < total; i++) out[i] = view.getUint8(i);
    return out;
  }
  throw new Error(`Unsupported glTF accessor componentType ${acc.componentType}`);
}


// Width and height from a PNG or JPEG header, without decoding the image. Returns null if unknown.
export function readImageSize(bytes) {
  if (!bytes || bytes.length < 24) return null;
  if (bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47) {
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const width = dv.getUint32(16, false);
    const height = dv.getUint32(20, false);
    return width > 0 && height > 0 ? { width, height } : null;
  }
  if (bytes[0] === 0xff && bytes[1] === 0xd8) {
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    let i = 2;
    while (i + 9 < bytes.length) {
      if (bytes[i] !== 0xff) return null;
      const marker = bytes[i + 1];
      if (marker === 0xff) { i += 1; continue; }
      if (marker >= 0xd0 && marker <= 0xd9) { i += 2; continue; }
      const len = dv.getUint16(i + 2, false);
      if (len < 2) return null;
      const isSof = marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc;
      if (isSof) {
        const height = dv.getUint16(i + 5, false);
        const width = dv.getUint16(i + 7, false);
        return width > 0 && height > 0 ? { width, height } : null;
      }
      i += 2 + len;
    }
  }
  return null;
}

const IMAGE_DATA_URI_RE = /^data:(image\/[a-z0-9.+-]+);base64,([A-Za-z0-9+/=]+)$/i;

// One entry per glTF image: the still-encoded bytes plus the size read from the header.
// Entries that cannot be resolved are null and their textures are skipped.
function collectImages(doc, buffers) {
  return (doc.images ?? []).map((img) => {
    try {
      let bytes = null;
      let mimeType = img.mimeType || '';
      if (Number.isInteger(img.bufferView)) {
        const bv = doc.bufferViews?.[img.bufferView];
        const buf = bv ? buffers[bv.buffer ?? 0] : null;
        if (!bv || !buf) return null;
        bytes = buf.subarray(bv.byteOffset ?? 0, (bv.byteOffset ?? 0) + bv.byteLength);
      } else if (typeof img.uri === 'string') {
        const m = img.uri.match(IMAGE_DATA_URI_RE);
        if (!m) return null;
        mimeType = mimeType || m[1];
        bytes = decodeBase64ToUint8(m[2]);
      }
      if (!bytes || bytes.length === 0) return null;
      const size = readImageSize(bytes);
      return { bytes, mimeType: mimeType || 'image/png', width: size?.width ?? 0, height: size?.height ?? 0 };
    } catch {
      return null;
    }
  });
}

// UV sets carried into the geometry: TEXCOORD_0 as "uv", TEXCOORD_1 as "uv1" (three.js channel 1).
const UV_SETS = 2;
const finiteVec2 = (v) => Array.isArray(v) && v.length === 2 && v.every(Number.isFinite);

// Which textures a glTF material asks for. A texture on a UV set beyond the ones loaded is left off.
// KHR_texture_transform (offset, rotation, scale, texCoord override) is honoured.
function materialTextureSlots(doc, m) {
  const pbr = m.pbrMetallicRoughness ?? {};
  const coat = m.extensions?.KHR_materials_clearcoat ?? null;
  const slots = [];
  const add = (info, slot, srgb, extra = {}) => {
    if (!info || !Number.isInteger(info.index)) return;
    const texDef = doc.textures?.[info.index];
    if (!texDef || !Number.isInteger(texDef.source)) return;
    const transform = info.extensions?.KHR_texture_transform ?? null;
    const channel = Number.isInteger(transform?.texCoord) ? transform.texCoord : (info.texCoord ?? 0);
    if (!Number.isInteger(channel) || channel < 0 || channel >= UV_SETS) return;
    const sampler = Number.isInteger(texDef.sampler) ? (doc.samplers?.[texDef.sampler] ?? null) : null;
    slots.push({
      slot,
      image: texDef.source,
      srgb,
      channel,
      wrapS: sampler?.wrapS ?? 10497,
      wrapT: sampler?.wrapT ?? 10497,
      transform: transform
        ? {
          offset: finiteVec2(transform.offset) ? transform.offset : null,
          rotation: Number.isFinite(transform.rotation) ? transform.rotation : 0,
          scale: finiteVec2(transform.scale) ? transform.scale : null,
        }
        : null,
      ...extra,
    });
  };
  add(pbr.baseColorTexture, 'map', true);
  add(pbr.metallicRoughnessTexture, 'metalRough', false);
  add(m.normalTexture, 'normalMap', false, { scale: m.normalTexture?.scale ?? 1 });
  add(m.occlusionTexture, 'aoMap', false, { strength: m.occlusionTexture?.strength ?? 1 });
  add(m.emissiveTexture, 'emissiveMap', true);
  if (coat) {
    add(coat.clearcoatTexture, 'clearcoatMap', false);
    add(coat.clearcoatRoughnessTexture, 'clearcoatRoughnessMap', false);
    add(coat.clearcoatNormalTexture, 'clearcoatNormalMap', false, { scale: coat.clearcoatNormalTexture?.scale ?? 1 });
  }
  return slots;
}

const textureKey = (slot) => `${slot.image}|${slot.srgb ? 's' : 'l'}|${slot.channel}|${slot.wrapS}|${slot.wrapT}|${slot.transform ? JSON.stringify(slot.transform) : ''}`;
const clamp01 = (v, fallback) => (Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : fallback);

function buildGroupFromDoc(doc, buffers) {
  if (!Array.isArray(doc.scenes) || doc.scenes.length !== 1) {
    throw new Error(`glTF must declare exactly 1 scene (found ${doc.scenes?.length ?? 0})`);
  }
  const sceneIdx = Number.isInteger(doc.scene) ? doc.scene : 0;
  if (sceneIdx !== 0 || !Array.isArray(doc.scenes[0]?.nodes) || doc.scenes[0].nodes.length < 1) {
    throw new Error('glTF scene 0 must contain at least 1 root node');
  }

  const images = collectImages(doc, buffers);
  const materials = (doc.materials ?? []).map((m) => {
    const pbr = m.pbrMetallicRoughness ?? {};
    const c = pbr.baseColorFactor ?? [0.65, 0.62, 0.58, 1];
    const emissive = m.emissiveFactor ?? [0, 0, 0];
    const emissiveStrength = m.extensions?.KHR_materials_emissive_strength?.emissiveStrength ?? 1;
    const isBlend = m.alphaMode === 'BLEND' || (c[3] !== undefined && c[3] < 0.99);
    const params = {
      color: new THREE.Color().setRGB(c[0], c[1], c[2], THREE.LinearSRGBColorSpace),
      metalness: pbr.metallicFactor ?? 0.1,
      roughness: pbr.roughnessFactor ?? 0.65,
      emissive: new THREE.Color().setRGB(emissive[0], emissive[1], emissive[2], THREE.LinearSRGBColorSpace),
      emissiveIntensity: Number.isFinite(emissiveStrength) && emissiveStrength >= 0 ? emissiveStrength : 1,
      transparent: isBlend,
      opacity: c[3] ?? 1,
      side: m.doubleSided ? THREE.DoubleSide : THREE.FrontSide,
    };
    // Only coated materials pay for the physical shader; everything else stays standard.
    const coat = m.extensions?.KHR_materials_clearcoat;
    const mat = coat
      ? new THREE.MeshPhysicalMaterial({
        ...params,
        clearcoat: clamp01(coat.clearcoatFactor, 0),
        clearcoatRoughness: clamp01(coat.clearcoatRoughnessFactor, 0),
      })
      : new THREE.MeshStandardMaterial(params);
    mat.name = m.name || '';
    const slots = materialTextureSlots(doc, m).filter((s) => images[s.image]);
    if (slots.length > 0) {
      // Untextured values (what the material shows while its textures are not resident) and the
      // glTF factors that apply once they are.
      mat.userData.gltf = {
        slots,
        flat: { color: mat.color.clone(), metalness: mat.metalness, roughness: mat.roughness },
        baseColorFactor: pbr.baseColorFactor ?? null,
        metallicFactor: pbr.metallicFactor ?? 1,
        roughnessFactor: pbr.roughnessFactor ?? 1,
        alphaTest: m.alphaMode === 'MASK' ? (m.alphaCutoff ?? 0.5) : 0,
        average: null,
      };
    }
    return mat;
  });
  const defaultMat = new THREE.MeshStandardMaterial({ color: 0x6f685f, metalness: 0.2, roughness: 0.7 });

  function buildMeshObject(meshDef) {
    const group = new THREE.Group();
    group.name = meshDef.name || 'mesh';
    for (const prim of meshDef.primitives ?? []) {
      const geo = new THREE.BufferGeometry();
      const pos = readAccessorArray(doc, buffers, prim.attributes.POSITION, { requireFloat: true });
      geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      if (prim.attributes.NORMAL !== undefined) {
        const norm = readAccessorArray(doc, buffers, prim.attributes.NORMAL);
        geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
      }
      for (let set = 0; set < UV_SETS; set++) {
        const acc = prim.attributes[`TEXCOORD_${set}`];
        if (acc === undefined) continue;
        const uv = readAccessorArray(doc, buffers, acc);
        const uvNormalized = doc.accessors[acc]?.normalized === true;
        geo.setAttribute(set === 0 ? 'uv' : `uv${set}`, new THREE.BufferAttribute(uv, 2, uvNormalized));
      }
      if (prim.indices !== undefined) {
        const idx = readAccessorArray(doc, buffers, prim.indices);
        geo.setIndex(new THREE.BufferAttribute(idx, 1));
      }
      if (!geo.getAttribute('normal')) geo.computeVertexNormals();
      const mat = Number.isInteger(prim.material) ? (materials[prim.material] || defaultMat) : defaultMat;
      const mesh = new THREE.Mesh(geo, mat);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      group.add(mesh);
    }
    return group;
  }

  const root = new THREE.Group();
  const nodes = doc.nodes ?? [];
  const visited = new Set();

  function buildNode(nodeIdx) {
    if (visited.has(nodeIdx)) throw new Error(`glTF node ${nodeIdx} has multiple parents or cycle`);
    visited.add(nodeIdx);
    const n = nodes[nodeIdx];
    const obj = new THREE.Group();
    obj.name = n?.name || `node_${nodeIdx}`;
    if (Array.isArray(n?.matrix) && n.matrix.length === 16) {
      const m = new THREE.Matrix4().fromArray(n.matrix);
      m.decompose(obj.position, obj.quaternion, obj.scale);
    } else {
      if (Array.isArray(n?.translation)) obj.position.fromArray(n.translation);
      if (Array.isArray(n?.rotation)) obj.quaternion.fromArray(n.rotation);
      if (Array.isArray(n?.scale)) obj.scale.fromArray(n.scale);
    }
    if (Number.isInteger(n?.mesh) && doc.meshes?.[n.mesh]) {
      obj.add(buildMeshObject(doc.meshes[n.mesh]));
    }
    for (const childIdx of n?.children ?? []) {
      obj.add(buildNode(childIdx));
    }
    return obj;
  }

  for (const rIdx of doc.scenes[0].nodes) {
    root.add(buildNode(rIdx));
  }
  root.userData.gltfTextures = {
    images,
    materials: materials.filter((mat) => mat.userData.gltf),
    live: new Map(),
    generation: 0,
  };
  return root;
}


// ---- Textures -------------------------------------------------------------------------------
// parseEmbeddedGltf / parseGlb stay synchronous and build geometry with untextured materials.
// Textures are attached afterwards with applyModelTextures and can be dropped again with
// releaseModelTextures, so a viewer can keep many pieces in the scene while only the ones that
// matter for the current view hold texture memory.

// The images a model would upload: [{ width, height }], one per image that a material uses.
export function modelTextureImages(root) {
  const state = root?.userData?.gltfTextures;
  if (!state) return [];
  const used = new Set();
  for (const mat of state.materials) for (const s of mat.userData.gltf.slots) used.add(s.image);
  return [...used].sort((a, b) => a - b).map((i) => ({ width: state.images[i].width, height: state.images[i].height }));
}

export function modelHasTextures(root) {
  return (root?.userData?.gltfTextures?.materials.length ?? 0) > 0;
}

async function decodeImageInBrowser(image, target) {
  const blob = new Blob([image.bytes], { type: image.mimeType });
  const resize = target.scaled ? { resizeWidth: target.width, resizeHeight: target.height, resizeQuality: 'high' } : {};
  if (typeof createImageBitmap === 'function') {
    try {
      return await createImageBitmap(blob, { premultiplyAlpha: 'none', colorSpaceConversion: 'none', ...resize });
    } catch {
      // Older engines reject the options bag; fall through to the <img> path, which also resizes.
    }
  }
  const url = URL.createObjectURL(blob);
  try {
    const img = new Image();
    img.decoding = 'async';
    await new Promise((resolve, reject) => {
      img.onload = resolve;
      img.onerror = () => reject(new Error('embedded image failed to decode'));
      img.src = url;
    });
    const canvas = document.createElement('canvas');
    canvas.width = target.scaled ? target.width : img.naturalWidth;
    canvas.height = target.scaled ? target.height : img.naturalHeight;
    canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas;
  } finally {
    URL.revokeObjectURL(url);
  }
}

// Mean colour of a decoded image as linear RGB, or null when it cannot be read back.
function averageColor(source) {
  try {
    if (typeof document === 'undefined') return null;
    const canvas = document.createElement('canvas');
    canvas.width = 4;
    canvas.height = 4;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(source, 0, 0, 4, 4);
    const px = ctx.getImageData(0, 0, 4, 4).data;
    let r = 0; let g = 0; let b = 0;
    for (let i = 0; i < px.length; i += 4) { r += px[i]; g += px[i + 1]; b += px[i + 2]; }
    const n = px.length / 4;
    return new THREE.Color().setRGB(r / n / 255, g / n / 255, b / n / 255, THREE.SRGBColorSpace);
  } catch {
    return null;
  }
}

function disposeTexture(tex) {
  const img = tex.image;
  tex.dispose();
  if (img && typeof img.close === 'function') img.close();
}

function applyFlat(mat) {
  const info = mat.userData.gltf;
  mat.map = null;
  mat.roughnessMap = null;
  mat.metalnessMap = null;
  mat.normalMap = null;
  mat.aoMap = null;
  mat.emissiveMap = null;
  if (mat.isMeshPhysicalMaterial) {
    mat.clearcoatMap = null;
    mat.clearcoatRoughnessMap = null;
    mat.clearcoatNormalMap = null;
  }
  mat.alphaTest = 0;
  mat.metalness = info.flat.metalness;
  mat.roughness = info.flat.roughness;
  if (info.average && info.baseColorFactor) {
    mat.color.setRGB(
      info.average.r * info.baseColorFactor[0],
      info.average.g * info.baseColorFactor[1],
      info.average.b * info.baseColorFactor[2],
      THREE.LinearSRGBColorSpace,
    );
  } else if (info.average) {
    mat.color.copy(info.average);
  } else {
    mat.color.copy(info.flat.color);
  }
  mat.needsUpdate = true;
}

// Decode and attach every texture the model's materials reference.
//   maxDim:     longest side allowed on this device; larger images are downscaled before upload.
//   anisotropy: anisotropic filtering level for the created textures.
//   decode:     async (image, target) => drawable. Defaults to the browser decoder; tests inject one.
// Resolves to { textures, bytes } (estimated GPU bytes including mipmaps). Safe to call again
// after releaseModelTextures. If the model is released or disposed while images are decoding,
// the partial result is thrown away and { textures: 0, bytes: 0, stale: true } is returned.
export async function applyModelTextures(root, { maxDim = 1024, anisotropy = 1, decode = decodeImageInBrowser } = {}) {
  const state = root?.userData?.gltfTextures;
  if (!state || state.materials.length === 0) return { textures: 0, bytes: 0 };
  if (typeof TextureClass !== 'function') throw new Error('no texture class available');
  if (state.live.size > 0) releaseModelTextures(root);
  const generation = ++state.generation;
  const created = new Map();
  const drawables = new Map();
  let bytes = 0;
  const stale = () => state.generation !== generation;
  const abandon = () => {
    for (const tex of created.values()) disposeTexture(tex);
    return { textures: 0, bytes: 0, stale: true };
  };

  for (const mat of state.materials) {
    for (const slot of mat.userData.gltf.slots) {
      const key = textureKey(slot);
      if (created.has(key)) continue;
      const image = state.images[slot.image];
      const sizeKnown = image.width > 0 && image.height > 0;
      const target = sizeKnown ? fitTextureSize(image.width, image.height, maxDim) : { width: maxDim, height: maxDim, scaled: true };
      const drawKey = slot.image;
      let drawable = drawables.get(drawKey);
      if (!drawable) {
        try {
          drawable = await decode(image, target);
        } catch (err) {
          if (stale()) return abandon();
          console.warn('glTF texture skipped:', err?.message ?? err);
          created.set(key, null);
          continue;
        }
        if (stale()) {
          if (typeof drawable?.close === 'function') drawable.close();
          return abandon();
        }
        drawables.set(drawKey, drawable);
      }
      const tex = new TextureClass(drawable);
      tex.needsUpdate = true;
      tex.flipY = false;
      if (slot.srgb) tex.colorSpace = THREE.SRGBColorSpace;
      tex.wrapS = slot.wrapS === 33071 ? WRAP_CLAMP : WRAP_REPEAT;
      tex.wrapT = slot.wrapT === 33071 ? WRAP_CLAMP : WRAP_REPEAT;
      tex.anisotropy = Math.max(1, anisotropy);
      tex.channel = slot.channel;
      if (slot.transform) {
        if (slot.transform.offset) tex.offset.fromArray(slot.transform.offset);
        if (slot.transform.scale) tex.repeat.fromArray(slot.transform.scale);
        tex.rotation = slot.transform.rotation ?? 0;
      }
      const w = drawable?.width || target.width;
      const h = drawable?.height || target.height;
      tex.userData.gpuBytes = textureBytes(w, h);
      bytes += tex.userData.gpuBytes;
      created.set(key, tex);
      if (slot.slot === 'map' && !mat.userData.gltf.average) mat.userData.gltf.average = averageColor(drawable);
    }
  }
  if (stale()) return abandon();

  let count = 0;
  for (const mat of state.materials) {
    const info = mat.userData.gltf;
    for (const slot of info.slots) {
      const tex = created.get(textureKey(slot));
      if (!tex) continue;
      if (slot.slot === 'map') {
        mat.map = tex;
        const f = info.baseColorFactor ?? [1, 1, 1, 1];
        mat.color.setRGB(f[0], f[1], f[2], THREE.LinearSRGBColorSpace);
        mat.alphaTest = info.alphaTest;
      } else if (slot.slot === 'metalRough') {
        mat.roughnessMap = tex;
        mat.metalnessMap = tex;
        mat.roughness = info.roughnessFactor;
        mat.metalness = info.metallicFactor;
      } else if (slot.slot === 'normalMap') {
        mat.normalMap = tex;
        // glTF textures are not flipped vertically and no tangents are loaded, so the green
        // channel has to be inverted for screen-space derivative tangents.
        mat.normalScale.set(slot.scale, -slot.scale);
      } else if (slot.slot === 'aoMap') {
        mat.aoMap = tex;
        mat.aoMapIntensity = slot.strength;
      } else if (slot.slot === 'emissiveMap') {
        mat.emissiveMap = tex;
      } else if (!mat.isMeshPhysicalMaterial) {
        continue;
      } else if (slot.slot === 'clearcoatMap') {
        mat.clearcoatMap = tex;
      } else if (slot.slot === 'clearcoatRoughnessMap') {
        mat.clearcoatRoughnessMap = tex;
      } else if (slot.slot === 'clearcoatNormalMap') {
        mat.clearcoatNormalMap = tex;
        mat.clearcoatNormalScale.set(slot.scale, -slot.scale);
      }
    }
    mat.needsUpdate = true;
  }
  for (const [key, tex] of created.entries()) {
    if (tex) { state.live.set(key, tex); count += 1; }
  }
  return { textures: count, bytes };
}

// Drop every texture of the model from the GPU and return its materials to their untextured
// look (tinted with the average colour of the base colour map once that is known).
export function releaseModelTextures(root) {
  const state = root?.userData?.gltfTextures;
  if (!state) return 0;
  state.generation += 1;
  for (const mat of state.materials) applyFlat(mat);
  let n = 0;
  for (const tex of state.live.values()) { disposeTexture(tex); n += 1; }
  state.live.clear();
  return n;
}

export function modelTextureBytes(root) {
  let bytes = 0;
  for (const tex of root?.userData?.gltfTextures?.live.values() ?? []) bytes += tex.userData.gpuBytes ?? 0;
  return bytes;
}

// Free everything a parsed model holds on the GPU: textures, geometries and materials.
export function disposeModel(root) {
  if (!root) return;
  releaseModelTextures(root);
  const geometries = new Set();
  const materials = new Set();
  root.traverse((obj) => {
    if (obj.geometry) geometries.add(obj.geometry);
    if (Array.isArray(obj.material)) obj.material.forEach((m) => materials.add(m));
    else if (obj.material) materials.add(obj.material);
  });
  for (const g of geometries) g.dispose();
  for (const m of materials) m.dispose();
  if (root.userData.gltfTextures) {
    root.userData.gltfTextures.images = [];
    root.userData.gltfTextures.materials = [];
  }
}


// ---- Draw-call relief -----------------------------------------------------------------------
// Blender exports one mesh per object, so a single piece can cost hundreds of draw calls (and
// as many again in the shadow pass). mergeModelByMaterial bakes every static mesh of a parsed
// model into one mesh per material. The result renders the same; node names and per-node
// transforms are gone, so only use it on models that are displayed, not inspected.
export function mergeModelByMaterial(root) {
  root.updateMatrixWorld(true);
  const inv = new THREE.Matrix4().copy(root.matrixWorld).invert();
  const buckets = new Map();
  const sources = [];
  root.traverse((obj) => {
    if (!obj.isMesh || Array.isArray(obj.material)) return;
    const geo = obj.geometry;
    const pos = geo?.getAttribute('position');
    const norm = geo?.getAttribute('normal');
    if (!pos || !norm) return;
    const uv = geo.getAttribute('uv');
    const uv1 = geo.getAttribute('uv1');
    const key = `${obj.material.uuid}|${uv ? 'uv' : 'nouv'}|${uv1 ? 'uv1' : 'nouv1'}`;
    if (!buckets.has(key)) buckets.set(key, { material: obj.material, hasUv: Boolean(uv), hasUv1: Boolean(uv1), parts: [], verts: 0, indices: 0 });
    const b = buckets.get(key);
    b.parts.push(obj);
    b.verts += pos.count;
    b.indices += geo.index ? geo.index.count : pos.count;
    sources.push(obj);
  });
  if (sources.length <= buckets.size) return root;

  const merged = [];
  const m = new THREE.Matrix4();
  const v = new THREE.Vector3();
  for (const b of buckets.values()) {
    const position = new Float32Array(b.verts * 3);
    const normal = new Float32Array(b.verts * 3);
    const uvOut = b.hasUv ? new Float32Array(b.verts * 2) : null;
    const uv1Out = b.hasUv1 ? new Float32Array(b.verts * 2) : null;
    const index = b.verts > 65535 ? new Uint32Array(b.indices) : new Uint16Array(b.indices);
    let vOff = 0;
    let iOff = 0;
    for (const obj of b.parts) {
      const geo = obj.geometry;
      const pos = geo.getAttribute('position');
      const norm = geo.getAttribute('normal');
      const uv = geo.getAttribute('uv');
      const uv1 = geo.getAttribute('uv1');
      m.multiplyMatrices(inv, obj.matrixWorld);
      const e = m.elements;
      const flipped = m.determinant() < 0;
      // normal matrix = inverse transpose of the upper 3x3; cofactors are enough before normalising
      const c00 = e[5] * e[10] - e[6] * e[9];
      const c01 = e[6] * e[8] - e[4] * e[10];
      const c02 = e[4] * e[9] - e[5] * e[8];
      const c10 = e[2] * e[9] - e[1] * e[10];
      const c11 = e[0] * e[10] - e[2] * e[8];
      const c12 = e[1] * e[8] - e[0] * e[9];
      const c20 = e[1] * e[6] - e[2] * e[5];
      const c21 = e[2] * e[4] - e[0] * e[6];
      const c22 = e[0] * e[5] - e[1] * e[4];
      const sign = flipped ? -1 : 1;
      for (let i = 0; i < pos.count; i++) {
        v.fromBufferAttribute(pos, i).applyMatrix4(m);
        position[(vOff + i) * 3] = v.x;
        position[(vOff + i) * 3 + 1] = v.y;
        position[(vOff + i) * 3 + 2] = v.z;
        const nx = norm.getX(i);
        const ny = norm.getY(i);
        const nz = norm.getZ(i);
        let ox = (c00 * nx + c01 * ny + c02 * nz) * sign;
        let oy = (c10 * nx + c11 * ny + c12 * nz) * sign;
        let oz = (c20 * nx + c21 * ny + c22 * nz) * sign;
        const len = Math.hypot(ox, oy, oz) || 1;
        ox /= len; oy /= len; oz /= len;
        normal[(vOff + i) * 3] = ox;
        normal[(vOff + i) * 3 + 1] = oy;
        normal[(vOff + i) * 3 + 2] = oz;
        if (uvOut) {
          uvOut[(vOff + i) * 2] = uv.getX(i);
          uvOut[(vOff + i) * 2 + 1] = uv.getY(i);
        }
        if (uv1Out) {
          uv1Out[(vOff + i) * 2] = uv1.getX(i);
          uv1Out[(vOff + i) * 2 + 1] = uv1.getY(i);
        }
      }
      const count = geo.index ? geo.index.count : pos.count;
      for (let i = 0; i < count; i += 3) {
        const a = geo.index ? geo.index.getX(i) : i;
        const b1 = geo.index ? geo.index.getX(i + 1) : i + 1;
        const c = geo.index ? geo.index.getX(i + 2) : i + 2;
        index[iOff + i] = vOff + a;
        index[iOff + i + 1] = vOff + (flipped ? c : b1);
        index[iOff + i + 2] = vOff + (flipped ? b1 : c);
      }
      vOff += pos.count;
      iOff += count;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(position, 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(normal, 3));
    if (uvOut) geo.setAttribute('uv', new THREE.BufferAttribute(uvOut, 2));
    if (uv1Out) geo.setAttribute('uv1', new THREE.BufferAttribute(uv1Out, 2));
    geo.setIndex(new THREE.BufferAttribute(index, 1));
    const mesh = new THREE.Mesh(geo, b.material);
    mesh.name = b.material.name || 'merged';
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    merged.push(mesh);
  }
  for (const obj of sources) {
    obj.geometry.dispose();
    obj.removeFromParent();
  }
  // drop the now-empty node tree, keep anything that was not merged
  for (const child of [...root.children]) {
    let keeps = false;
    child.traverse((o) => { if (o.isMesh) keeps = true; });
    if (!keeps) root.remove(child);
  }
  for (const mesh of merged) root.add(mesh);
  return root;
}

// Text (or an already parsed object) of an embedded .gltf. Throws GltfPolicyError when the
// document breaks the untrusted-input policy; nothing is built in that case.
export function parseEmbeddedGltf(jsonText) {
  let doc;
  if (typeof jsonText === 'string') {
    doc = parseAndCheckGltfText(jsonText).doc;
  } else {
    doc = jsonText;
    const verdict = validateGltfDocument(doc);
    if (!verdict.ok) throw new GltfPolicyError(`glTF refused: ${verdict.errors.join('; ')}`);
  }
  const buffers = (doc.buffers ?? []).map((b, i) => {
    const m = typeof b.uri === 'string' && b.uri.match(DATA_URI_RE);
    if (!m) throw new GltfPolicyError(`buffer ${i} must use an embedded base64 data URI`);
    return decodeBase64ToUint8(m[1]);
  });
  return buildGroupFromDoc(doc, buffers);
}

export function parseGlb(arrayBuffer) {
  const { jsonText, bin } = readGlbChunks(arrayBuffer, GLTF_LIMITS);
  const { doc } = parseAndCheckGltfText(jsonText, { glbBin: bin });
  const buffers = (doc.buffers ?? []).map((b, i) => {
    if (i === 0 && b.uri === undefined && bin) return bin;
    const m = typeof b.uri === 'string' && b.uri.match(DATA_URI_RE);
    if (!m) throw new GltfPolicyError(`buffer ${i} must be the GLB binary chunk or an embedded base64 data URI`);
    return decodeBase64ToUint8(m[1]);
  });
  return buildGroupFromDoc(doc, buffers);
}

// Fetch and parse a piece. merge: true collapses it to one mesh per material (see above).
export async function loadPartModel(url, { merge = false } = {}) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  const root = url.toLowerCase().endsWith('.glb')
    ? parseGlb(await res.arrayBuffer())
    : parseEmbeddedGltf(await res.text());
  return merge ? mergeModelByMaterial(root) : root;
}
