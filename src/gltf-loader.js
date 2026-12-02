// Lightweight offline glTF 2.0 (embedded JSON and binary GLB) loader for Three.js.
// Enforces the exact same single-scene and unnormalized float32 POSITION rules as tools/desk-check/lib/glb-geometry.mjs.
import * as THREE from '../vendor/three.mjs';

const GLB_MAGIC = 0x46546c67;
const CHUNK_JSON = 0x4e4f534a;
const CHUNK_BIN = 0x004e4942;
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

function buildGroupFromDoc(doc, buffers) {
  if (!Array.isArray(doc.scenes) || doc.scenes.length !== 1) {
    throw new Error(`glTF must declare exactly 1 scene (found ${doc.scenes?.length ?? 0})`);
  }
  const sceneIdx = Number.isInteger(doc.scene) ? doc.scene : 0;
  if (sceneIdx !== 0 || !Array.isArray(doc.scenes[0]?.nodes) || doc.scenes[0].nodes.length < 1) {
    throw new Error('glTF scene 0 must contain at least 1 root node');
  }

  const materials = (doc.materials ?? []).map((m) => {
    const pbr = m.pbrMetallicRoughness ?? {};
    const c = pbr.baseColorFactor ?? [0.65, 0.62, 0.58, 1];
    const emissive = m.emissiveFactor ?? [0, 0, 0];
    const emissiveStrength = m.extensions?.KHR_materials_emissive_strength?.emissiveStrength ?? 1;
    const isBlend = m.alphaMode === 'BLEND' || (c[3] !== undefined && c[3] < 0.99);
    return new THREE.MeshStandardMaterial({
      color: new THREE.Color().setRGB(c[0], c[1], c[2], THREE.LinearSRGBColorSpace),
      metalness: pbr.metallicFactor ?? 0.1,
      roughness: pbr.roughnessFactor ?? 0.65,
      emissive: new THREE.Color().setRGB(emissive[0], emissive[1], emissive[2], THREE.LinearSRGBColorSpace),
      emissiveIntensity: emissiveStrength,
      transparent: isBlend,
      opacity: c[3] ?? 1,
      side: m.doubleSided ? THREE.DoubleSide : THREE.FrontSide,
    });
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
      if (prim.attributes.TEXCOORD_0 !== undefined) {
        const uv = readAccessorArray(doc, buffers, prim.attributes.TEXCOORD_0);
        geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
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
  return root;
}

export function parseEmbeddedGltf(jsonText) {
  const doc = typeof jsonText === 'string' ? JSON.parse(jsonText) : jsonText;
  const buffers = (doc.buffers ?? []).map((b, i) => {
    const m = typeof b.uri === 'string' && b.uri.match(DATA_URI_RE);
    if (!m) throw new Error(`buffer ${i} must use an embedded base64 data URI`);
    return decodeBase64ToUint8(m[1]);
  });
  return buildGroupFromDoc(doc, buffers);
}

export function parseGlb(arrayBuffer) {
  const bytes = new Uint8Array(arrayBuffer);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (view.getUint32(0, true) !== GLB_MAGIC) throw new Error('Invalid GLB header');
  const jsonLen = view.getUint32(12, true);
  if (view.getUint32(16, true) !== CHUNK_JSON) throw new Error('Missing GLB JSON chunk');
  const doc = JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + jsonLen)));
  const binOff = 20 + jsonLen;
  const binLen = view.getUint32(binOff, true);
  if (view.getUint32(binOff + 4, true) !== CHUNK_BIN) throw new Error('Missing GLB BIN chunk');
  const bin = bytes.subarray(binOff + 8, binOff + 8 + binLen);
  return buildGroupFromDoc(doc, [bin]);
}

export async function loadPartModel(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  if (url.toLowerCase().endsWith('.glb')) {
    return parseGlb(await res.arrayBuffer());
  }
  return parseEmbeddedGltf(await res.text());
}
