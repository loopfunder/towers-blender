// GPU budget policy for the 3D viewer. Pure functions only: no Three.js, no DOM, so every rule
// here can be unit-tested in Node. The viewer and the piece streamer read their numbers from here.

const MB = 1024 * 1024;

// Uncompressed RGBA8 size of one texture on the GPU. A full mip chain adds one third.
export function textureBytes(width, height, { mipmaps = true } = {}) {
  const w = Math.max(0, Math.floor(Number(width) || 0));
  const h = Math.max(0, Math.floor(Number(height) || 0));
  const base = w * h * 4;
  return mipmaps ? Math.ceil((base * 4) / 3) : base;
}

// Largest size that fits inside maxDim on both sides, keeping the aspect ratio. Never upscales.
export function fitTextureSize(width, height, maxDim) {
  const w = Math.max(1, Math.floor(Number(width) || 1));
  const h = Math.max(1, Math.floor(Number(height) || 1));
  const cap = Math.floor(Number(maxDim) || 0);
  const longest = Math.max(w, h);
  if (!(cap > 0) || longest <= cap) return { width: w, height: h, scaled: false };
  const k = cap / longest;
  return { width: Math.max(1, Math.round(w * k)), height: Math.max(1, Math.round(h * k)), scaled: true };
}

// GPU bytes for a list of images ({width, height}) after the per-device size cap.
// An image whose size could not be read is counted at the cap, so the estimate errs high.
export function estimatePieceTextureBytes(images, maxDim) {
  const cap = Number(maxDim) > 0 ? Number(maxDim) : 1024;
  let total = 0;
  for (const img of images ?? []) {
    const known = img.width > 0 && img.height > 0;
    const fit = known ? fitTextureSize(img.width, img.height, maxDim) : { width: cap, height: cap };
    total += textureBytes(fit.width, fit.height);
  }
  return total;
}

// Classify the device from navigator-like facts. Everything is passed in so tests can fake it.
export function detectDevice({
  userAgent = '',
  maxTouchPoints = 0,
  devicePixelRatio = 1,
  deviceMemory,
  hardwareConcurrency,
  saveData = false,
  screenWidth,
} = {}) {
  const ua = String(userAgent);
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && maxTouchPoints > 1);
  const android = /Android/.test(ua);
  const smallTouch = maxTouchPoints > 0 && Number.isFinite(screenWidth) && screenWidth <= 820;
  const mobile = ios || android || /Mobile|Silk|Kindle/.test(ua) || smallTouch;
  const lowMemory = Number.isFinite(deviceMemory) && deviceMemory <= 3;
  const fewCores = !ios && Number.isFinite(hardwareConcurrency) && hardwareConcurrency <= 4;
  const lowEnd = mobile && (lowMemory || fewCores || Boolean(saveData));
  const dpr = Number.isFinite(devicePixelRatio) && devicePixelRatio > 0 ? devicePixelRatio : 1;
  return { mobile, ios, lowEnd, devicePixelRatio: dpr };
}

// Read the same facts from the running browser (or return a desktop profile outside one).
export function detectBrowserDevice(win = typeof window !== 'undefined' ? window : undefined) {
  const nav = win?.navigator;
  if (!win || !nav) return detectDevice();
  return detectDevice({
    userAgent: nav.userAgent,
    maxTouchPoints: nav.maxTouchPoints ?? 0,
    devicePixelRatio: win.devicePixelRatio,
    deviceMemory: nav.deviceMemory,
    hardwareConcurrency: nav.hardwareConcurrency,
    saveData: nav.connection?.saveData === true,
    screenWidth: win.screen?.width,
  });
}

// Renderer and streaming limits per device class.
//   desktop: unchanged look (pixel ratio capped at 2, 2048 shadow map).
//   mobile:  pixel ratio 1.5, 1024 shadow map, 512 px textures, 96 MB of piece textures.
//   low-end mobile: 512 shadow map, hard shadow edge, 256 px textures, 48 MB of piece textures.
// The mobile texture budget sits far below the 300-400 MB at which iOS Safari kills a tab,
// because the same tab also holds the framebuffer, shadow map, environment maps and geometry.
export function renderCaps(device = {}) {
  const dpr = Number.isFinite(device.devicePixelRatio) && device.devicePixelRatio > 0 ? device.devicePixelRatio : 1;
  if (device.mobile && device.lowEnd) {
    return {
      tier: 'mobile-low',
      pixelRatio: Math.min(dpr, 1.5),
      shadowMapSize: 512,
      softShadows: false,
      maxAnisotropy: 1,
      maxTextureDim: 256,
      textureBudgetBytes: 48 * MB,
      maxTexturedPieces: 8,
      maxLivePieces: 16,
      maxConcurrentLoads: 1,
    };
  }
  if (device.mobile) {
    return {
      tier: 'mobile',
      pixelRatio: Math.min(dpr, 1.5),
      shadowMapSize: 1024,
      softShadows: true,
      maxAnisotropy: 2,
      maxTextureDim: 512,
      textureBudgetBytes: 96 * MB,
      maxTexturedPieces: 12,
      maxLivePieces: 24,
      maxConcurrentLoads: 1,
    };
  }
  return {
    tier: 'desktop',
    pixelRatio: Math.min(dpr, 2),
    shadowMapSize: 2048,
    softShadows: true,
    maxAnisotropy: 4,
    maxTextureDim: 1024,
    textureBudgetBytes: 384 * MB,
    maxTexturedPieces: 48,
    maxLivePieces: 96,
    maxConcurrentLoads: 2,
  };
}

// How much a piece matters for the current view; lower is more important.
// view: { eye: [x,y,z], focus?: [x,y,z], forward?: [x,y,z] (unit), halfFovRad? }
// A piece counts as near if it is near the camera or near the point the camera is heading for,
// so presets and fly-throughs pull in what they are about to show. Pieces outside the view cone
// are pushed back but stay ranked by distance.
export function viewPriority(view, center, radius = 0) {
  const d = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  const eye = view?.eye ?? [0, 0, 0];
  const r = Math.max(0, Number(radius) || 0);
  const eyeDist = Math.max(0, d(eye, center) - r);
  const focusDist = view?.focus ? Math.max(0, d(view.focus, center) - r) : Infinity;
  let score = Math.min(eyeDist, focusDist);
  if (view?.forward && eyeDist > 0) {
    const raw = d(eye, center);
    const cos = ((center[0] - eye[0]) * view.forward[0] + (center[1] - eye[1]) * view.forward[1] + (center[2] - eye[2]) * view.forward[2]) / raw;
    const half = Number.isFinite(view.halfFovRad) ? view.halfFovRad : Math.PI / 4;
    // widen the cone by the angle the piece itself covers
    const slack = Math.asin(Math.min(1, r / raw));
    const inCone = Math.acos(Math.max(-1, Math.min(1, cos))) <= half + slack;
    if (!inCone && focusDist > eyeDist) score = score * 2.5 + 1;
  }
  return score;
}

// Decide what each piece may hold on the GPU.
//   pieces: [{ id, priority, textureBytes, pinned?, tier? ('full' | 'flat' | 'proxy') }]
//   caps:   { textureBudgetBytes, maxTexturedPieces, maxLivePieces }
// Returns Map id -> 'full' (geometry + textures), 'flat' (geometry, untextured) or 'proxy'
// (placeholder only). Pinned pieces go first. A piece that is already resident gets a small
// bonus so two pieces at a similar distance do not swap every frame. The most important piece
// is always shown in full, even when it alone is over budget; nothing else may exceed it.
export function planResidency(pieces, caps, { stickiness = 0.85 } = {}) {
  const budget = Math.max(0, Number(caps?.textureBudgetBytes) || 0);
  const maxTextured = Math.max(1, Math.floor(Number(caps?.maxTexturedPieces) || 1));
  const maxLive = Math.max(maxTextured, Math.floor(Number(caps?.maxLivePieces) || maxTextured));
  const ranked = (pieces ?? []).map((p, i) => {
    const base = Number.isFinite(p.priority) ? p.priority : Number.MAX_VALUE;
    const sticky = p.tier === 'full' ? stickiness : p.tier === 'flat' ? (1 + stickiness) / 2 : 1;
    return { p, i, rank: base * sticky };
  });
  ranked.sort((a, b) => (Number(Boolean(b.p.pinned)) - Number(Boolean(a.p.pinned))) || (a.rank - b.rank) || (a.i - b.i));

  const plan = new Map();
  let usedBytes = 0;
  let textured = 0;
  let live = 0;
  for (const { p } of ranked) {
    const bytes = Math.max(0, Number(p.textureBytes) || 0);
    const fitsTextures = textured < maxTextured && (textured === 0 || usedBytes + bytes <= budget);
    if (fitsTextures && live < maxLive) {
      plan.set(p.id, 'full');
      usedBytes += bytes;
      textured += 1;
      live += 1;
    } else if (live < maxLive) {
      plan.set(p.id, 'flat');
      live += 1;
    } else {
      plan.set(p.id, 'proxy');
    }
  }
  return plan;
}

// Totals for a plan, used by tests and the on-page debug readout.
export function summarizePlan(pieces, plan) {
  const out = { full: 0, flat: 0, proxy: 0, textureBytes: 0 };
  for (const p of pieces ?? []) {
    const tier = plan.get(p.id) ?? 'proxy';
    out[tier] += 1;
    if (tier === 'full') out.textureBytes += Math.max(0, Number(p.textureBytes) || 0);
  }
  return out;
}

// Predicted texture memory if every piece were loaded in full with no cap (the scaling cliff).
export function unboundedTextureBytes(pieceCount, bytesPerPiece) {
  return Math.max(0, Math.floor(pieceCount)) * Math.max(0, bytesPerPiece);
}
