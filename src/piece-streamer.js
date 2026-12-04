// Keeps the set of glTF pieces that are resident on the GPU inside the device budget.
// Every piece owns a holder group that stays in the scene. Inside it lives one of:
//   proxy - a plain box the size of the piece (no per-piece GPU memory)
//   flat  - the real geometry with untextured materials
//   full  - the real geometry with its PBR textures
// Which tier a piece gets is decided by planResidency (gpu-budget.js) from how much it matters
// for the current view. Downgrades free memory first; upgrades then run one at a time.
import * as THREE from '../vendor/three.mjs';
import { estimatePieceTextureBytes, planResidency, viewPriority } from './gpu-budget.js';
import {
  applyModelTextures,
  disposeModel,
  loadPartModel,
  modelTextureImages,
  releaseModelTextures,
} from './gltf-loader.js';

const RANK = { proxy: 0, flat: 1, full: 2 };
const DEFAULT_OPS = {
  loadModel: (url) => loadPartModel(url, { merge: true }),
  textureImages: modelTextureImages,
  applyTextures: applyModelTextures,
  releaseTextures: releaseModelTextures,
  disposeModel,
};

// Describe a camera for viewPriority. focus is the point it orbits or is flying towards.
const _dir = new THREE.Vector3();
export function viewFromCamera(camera, focus) {
  camera.getWorldDirection(_dir);
  const halfV = ((camera.fov ?? 45) * Math.PI) / 360;
  const halfH = Math.atan(Math.tan(halfV) * Math.max(1, camera.aspect ?? 1));
  return {
    eye: [camera.position.x, camera.position.y, camera.position.z],
    focus: focus ? [focus.x, focus.y, focus.z] : undefined,
    forward: [_dir.x, _dir.y, _dir.z],
    halfFovRad: Math.min(Math.PI / 2, halfH + 0.12),
  };
}

export function createPieceStreamer({
  caps,
  ops = {},
  proxyColor = 0x7b8088,
  proxyOpacity = 1,
  defaultTextureBytes = 12 * 1024 * 1024,
  replanIntervalMs = 250,
  onModel,
  onTier,
  now = () => (typeof performance !== 'undefined' ? performance.now() : Date.now()),
} = {}) {
  const io = { ...DEFAULT_OPS, ...ops };
  const pieces = new Map();
  const proxyGeo = new THREE.BoxGeometry(1, 1, 1);
  const proxyMat = new THREE.MeshStandardMaterial({
    color: proxyColor,
    roughness: 0.82,
    metalness: 0.1,
    transparent: proxyOpacity < 1,
    opacity: proxyOpacity,
  });
  let view = { eye: [0, 0, 0] };
  let pinned = new Set();
  let pumping = false;
  let dirty = false;
  let disposed = false;
  let lastPlanAt = -Infinity;
  let waiters = [];
  let peakTextureBytes = 0;

  function liveTextureBytes() {
    let total = 0;
    for (const p of pieces.values()) if (p.tier === 'full') total += p.liveBytes;
    return total;
  }

  function placeProxy(piece) {
    const [w, h, d] = piece.proxySize;
    piece.proxy.scale.set(Math.max(0.01, w), Math.max(0.01, h), Math.max(0.01, d));
    piece.proxy.position.set(piece.proxyCenter[0], piece.proxyCenter[1], piece.proxyCenter[2]);
  }

  // Register a piece. holder: a Group already placed in the scene at the piece's transform.
  // center: world position used for ranking. proxySize: [w, h, d] of the placeholder box, sitting
  // on the holder's origin unless proxyCenter is given.
  function add({ id, url, holder, center, radius = 0, proxySize = [1, 1, 1], proxyCenter, textureBytes }) {
    if (pieces.has(id)) return pieces.get(id);
    const proxy = new THREE.Mesh(proxyGeo, proxyMat);
    proxy.castShadow = true;
    proxy.receiveShadow = true;
    proxy.userData = { id, kind: 'proxy' };
    const piece = {
      id,
      url,
      holder,
      center: [center[0], center[1], center[2]],
      radius,
      proxy,
      proxySize: [...proxySize],
      proxyCenter: proxyCenter ? [...proxyCenter] : [0, proxySize[1] / 2, 0],
      model: null,
      tier: 'proxy',
      want: 'proxy',
      priority: Infinity,
      textureBytes: Number.isFinite(textureBytes) ? textureBytes : defaultTextureBytes,
      liveBytes: 0,
      measured: false,
      failed: false,
      noTextures: false,
      deferred: false,
    };
    placeProxy(piece);
    holder.add(proxy);
    pieces.set(id, piece);
    dirty = true;
    return piece;
  }

  function setTier(piece, tier) {
    if (piece.tier === tier) return;
    piece.tier = tier;
    onTier?.(piece.id, tier);
  }

  // After the first real load the placeholder takes the true size of the piece.
  function measure(piece) {
    if (piece.measured || !piece.model) return;
    piece.measured = true;
    const box = new THREE.Box3().setFromObject(piece.model);
    if (box.isEmpty()) return;
    const size = box.getSize(new THREE.Vector3());
    const mid = box.getCenter(new THREE.Vector3());
    piece.proxySize = [size.x * 0.94, size.y * 0.97, size.z * 0.94];
    piece.proxyCenter = [mid.x, mid.y, mid.z];
    placeProxy(piece);
  }

  function dropTextures(piece) {
    if (piece.model) io.releaseTextures(piece.model);
    piece.liveBytes = 0;
    setTier(piece, 'flat');
  }

  function dropModel(piece) {
    if (piece.model) {
      piece.holder.remove(piece.model);
      io.disposeModel(piece.model);
      piece.model = null;
    }
    piece.liveBytes = 0;
    piece.proxy.visible = true;
    setTier(piece, 'proxy');
  }

  function replan() {
    lastPlanAt = now();
    dirty = false;
    const list = [];
    for (const p of pieces.values()) {
      p.priority = viewPriority(view, p.center, p.radius);
      list.push({ id: p.id, priority: p.priority, textureBytes: p.textureBytes, pinned: pinned.has(p.id), tier: p.tier });
    }
    const plan = planResidency(list, caps);
    for (const p of pieces.values()) {
      p.want = p.failed ? 'proxy' : (plan.get(p.id) ?? 'proxy');
      if (p.want === 'full' && p.noTextures) p.want = 'flat';
      // Free memory before anything new is allocated.
      if (RANK[p.want] < RANK[p.tier]) {
        if (p.want === 'proxy') dropModel(p);
        else dropTextures(p);
      }
    }
  }

  function nextUpgrade() {
    let best = null;
    for (const p of pieces.values()) {
      if (p.failed || p.deferred || RANK[p.want] <= RANK[p.tier]) continue;
      const a = [pinned.has(p.id) ? 0 : 1, p.priority];
      if (!best || a[0] < best.key[0] || (a[0] === best.key[0] && a[1] < best.key[1])) best = { p, key: a };
    }
    return best?.p ?? null;
  }

  async function stepUp(piece) {
    if (piece.tier === 'proxy') {
      let model;
      try {
        model = await io.loadModel(piece.url);
      } catch (err) {
        piece.failed = true;
        console.error(`Failed to load ${piece.id}:`, err);
        return;
      }
      if (disposed || !pieces.has(piece.id)) { io.disposeModel(model); return; }
      piece.model = model;
      const images = io.textureImages(model);
      piece.textureBytes = estimatePieceTextureBytes(images, caps.maxTextureDim);
      piece.holder.add(model);
      measure(piece);
      piece.proxy.visible = false;
      onModel?.(piece.id, model);
      setTier(piece, 'flat');
      return;
    }
    if (piece.tier === 'flat') {
      // The estimate may have changed now that the real image sizes are known; never start an
      // upload that would push the live total over the budget.
      const others = liveTextureBytes();
      if (others > 0 && others + piece.textureBytes > caps.textureBudgetBytes) {
        piece.deferred = true;
        return;
      }
      let res;
      try {
        res = await io.applyTextures(piece.model, { maxDim: caps.maxTextureDim, anisotropy: caps.maxAnisotropy });
      } catch (err) {
        console.warn(`Textures unavailable for ${piece.id}:`, err?.message ?? err);
        piece.textureBytes = 0;
        piece.noTextures = true;
        return;
      }
      if (disposed || res?.stale || piece.model === null) return;
      piece.liveBytes = res?.bytes ?? 0;
      if (piece.liveBytes > 0) piece.textureBytes = piece.liveBytes;
      setTier(piece, 'full');
      peakTextureBytes = Math.max(peakTextureBytes, liveTextureBytes());
    }
  }

  async function pump() {
    if (pumping || disposed) return;
    pumping = true;
    try {
      for (;;) {
        if (disposed) break;
        replan();
        const next = nextUpgrade();
        if (!next) break;
        await stepUp(next);
      }
    } finally {
      pumping = false;
      const done = waiters;
      waiters = [];
      for (const resolve of done) resolve();
    }
  }

  return {
    add,
    has: (id) => pieces.has(id),
    tierOf: (id) => pieces.get(id)?.tier ?? null,
    modelOf: (id) => pieces.get(id)?.model ?? null,
    // Pieces that must be shown in full regardless of distance (the selected one, a preset's subject).
    setPinned(ids) {
      const next = new Set(ids ?? []);
      if (next.size === pinned.size && [...next].every((id) => pinned.has(id))) return;
      pinned = next;
      dirty = true;
    },
    // Call every frame with the current camera. Re-plans a few times per second, or at once
    // when something changed (force, a new pin, a new piece).
    update(nextView, { force = false } = {}) {
      if (nextView) view = nextView;
      if (disposed || pumping) return;
      if (force || dirty || now() - lastPlanAt >= replanIntervalMs) {
        for (const p of pieces.values()) p.deferred = false;
        pump();
      }
    },
    // Resolves when no load or upload is in flight for the current view.
    settle() {
      if (disposed) return Promise.resolve();
      return new Promise((resolve) => {
        waiters.push(resolve);
        if (!pumping) pump();
      });
    },
    stats() {
      const out = { tier: caps.tier, pieces: pieces.size, full: 0, flat: 0, proxy: 0, failed: 0 };
      for (const p of pieces.values()) { out[p.tier] += 1; if (p.failed) out.failed += 1; }
      out.textureBytes = liveTextureBytes();
      out.peakTextureBytes = peakTextureBytes;
      out.textureBudgetBytes = caps.textureBudgetBytes;
      out.maxTextureDim = caps.maxTextureDim;
      return out;
    },
    dispose() {
      disposed = true;
      for (const p of pieces.values()) {
        if (p.model) { p.holder.remove(p.model); io.disposeModel(p.model); p.model = null; }
        p.holder.remove(p.proxy);
      }
      pieces.clear();
      proxyGeo.dispose();
      proxyMat.dispose();
    },
  };
}
