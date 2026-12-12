// Shared 3D viewer adapter for City of Towers in Blender.
// Loads the shared Loopfunder Help build viewer (hb-viewer/v1) at true world scale (metres),
// places every tower on its 12 x 10 grid plot, draws open-plot outlines and live construction
// markers via extras(THREE, scene), and drives replay visibility, named views, and guided avenue walk.
import { PITCH, PLOT_SIZE, framePresets, plotCenter } from './city-grid.js';

export const SHARED_VIEWER_URL = 'https://loopfunder.com/js/hb-viewer/v1/hb-viewer.js';
export const CATALOG_URL = 'https://loopfunder.com/catalog/towers-blender.json';

const TIER_COLORS = Object.freeze({
  starter: 0x2c6e5a,
  standard: 0x9b5c22,
  showcase: 0x6f3255,
});

export function pieceUrl(itemId) {
  const id = String(itemId || '').trim();
  return `https://loopfunder.com/help-build/towers-blender/piece/${encodeURIComponent(id)}`;
}

function normalizeRelativeUrl(raw) {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^(?:https?:\/\/|\/|\.\/|\.\.\/)/i.test(trimmed)) return trimmed;
  return `./${trimmed}`;
}

// True-scale placement in metres (+Y up) matching src/city-grid.js.
export function placeTower(piece, index = 0) {
  const id = piece?.item_id || piece?.id;
  const c = plotCenter(id);
  if (c) {
    return {
      position: [c.x, 0, c.z],
      rotationY: 0,
      scale: 1,
    };
  }
  return {
    position: [index * PITCH, 0, 0],
    rotationY: 0,
    scale: 1,
  };
}

// Convert { pos: [x,y,z], target: [tx,ty,tz] } into hb-viewer setCamera options.
export function poseToCameraOpts(pos, target, extra = {}) {
  const dx = pos[0] - target[0];
  const dy = pos[1] - target[1];
  const dz = pos[2] - target[2];
  const distance = Math.max(1, Math.hypot(dx, dy, dz));
  const horiz = Math.hypot(dx, dz);
  const azimuth = (Math.atan2(dx, dz) * 180) / Math.PI;
  const rawEl = (Math.atan2(dy, horiz) * 180) / Math.PI;
  // Keep elevation >= 2.5 deg so OrbitControls maxPolarAngle never snaps the camera upward.
  const elevation = Math.min(84, Math.max(2.5, rawEl));
  return {
    target: [target[0], target[1], target[2]],
    azimuth,
    elevation,
    distance,
    ...extra,
  };
}

// Frame a tower from the street, independent of the previous skyline or walking camera.
// A mill with sails on the diagonal bearing, a cistern and a marquee need different sight lines.
const TOWER_VIEWS = {
  p005: [-21, 12], p008: [34, 10], p010: [21, 25],
  p012: [11, 14], p030: [-33, 11], p040: [-23, 12],
};

export function towerCamera(id, size, aspect) {
  const c = plotCenter(id);
  if (!c || !Array.isArray(size) || size.length !== 3 ||
      !size.every((v) => Number.isFinite(v) && v > 0) || !(aspect > 0)) return null;
  const [width, height, depth] = size;
  const [azimuth, elevation] = TOWER_VIEWS[id] ?? [24, 14];
  const a = azimuth * Math.PI / 180;
  const e = elevation * Math.PI / 180;
  const fov = 46;
  const halfFov = Math.tan(fov * Math.PI / 360);
  const aim = height * 0.45;
  // Solve all eight bounding corners against the frustum. Leave room below
  // for the active maker credit and above for the walking control.
  let distance = 1;
  for (const x of [-width / 2, width / 2]) {
    for (const y of [-aim, height - aim]) {
      for (const z of [-depth / 2, depth / 2]) {
        const across = x * Math.cos(a) - z * Math.sin(a);
        const along = x * Math.sin(a) + z * Math.cos(a);
        const up = y * Math.cos(e) - along * Math.sin(e);
        const toward = along * Math.cos(e) + y * Math.sin(e);
        distance = Math.max(distance,
          toward + Math.abs(across) / (halfFov * aspect * 0.91),
          toward + Math.abs(up) / (halfFov * (up < 0 ? 0.69 : 0.85)));
      }
    }
  }
  return { target: [c.x, aim, c.z], azimuth, elevation, distance, fov, duration: 650 };
}

// Guided slow camera steps along the south avenue at street/eye level looking across the row of towers.
export function avenueWalkWaypoints(builtTowers) {
  const list = (builtTowers ?? []).filter((t) => Number.isFinite(t?.x) && Number.isFinite(t?.z));
  if (list.length === 0) return [];
  let minX = Infinity;
  let maxX = -Infinity;
  let sumZ = 0;
  for (const t of list) {
    minX = Math.min(minX, t.x);
    maxX = Math.max(maxX, t.x);
    sumZ += t.z;
  }
  const rowZ = sumZ / list.length;
  const avenueZ = rowZ + PITCH * 0.55; // along the avenue in front of the row
  const startX = minX - 24;
  const endX = maxX + 18;
  const count = 5;
  const steps = [];
  for (let i = 0; i < count; i++) {
    const frac = i / (count - 1);
    const camX = startX + (endX - startX) * frac;
    const lookX = camX + 46;
    const lookZ = rowZ + 4;
    // Camera at ~7 m eye-above-street height looking slightly down-avenue toward the facades
    const pos = [camX, 7.2, avenueZ];
    const target = [lookX, 3.2, lookZ];
    steps.push(poseToCameraOpts(pos, target, { duration: i === 0 ? 1100 : 2400 }));
  }
  return steps;
}

export function fallbackCatalogFromIndex(indexData) {
  const items = Array.isArray(indexData?.items) ? indexData.items : [];
  const pieces = items
    .filter((item) => item?.built && item?.part?.gltfUrl)
    .map((item) => {
      const extent = item.geometry?.bounds?.extent;
      const sizeM = Array.isArray(extent) && extent.length >= 3
        ? [Number(extent[0]) || 24, Number(extent[1]) || 36, Number(extent[2]) || 24]
        : [24, Number(item.geometry?.height_m) || 36, 24];
      return {
        item_id: item.id,
        title: item.part?.title ?? item.title,
        maker: item.builder || '~towers-seed',
        piece_url: item.pieceUrl || pieceUrl(item.id),
        thumbnail_url: normalizeRelativeUrl(item.preview),
        files: {
          gltf: { url: normalizeRelativeUrl(item.part.gltfUrl) },
        },
        size_m: sizeM,
      };
    });

  return {
    version: 1,
    project: {
      slug: 'towers-blender',
      title: 'City of Towers in Blender',
      piece_count: pieces.length,
    },
    pieces,
  };
}

export function mergeCatalogIntoIndex(indexData, catalogDoc) {
  const livePieces = Array.isArray(catalogDoc?.pieces) ? catalogDoc.pieces : [];
  const liveById = new Map(livePieces.map((p) => [p.item_id || p.id, p]));
  const items = (indexData?.items ?? []).map((item) => {
    const live = liveById.get(item.id);
    if (!live) {
      return item.built ? { ...item, pieceUrl: item.pieceUrl || pieceUrl(item.id) } : item;
    }
    return {
      ...item,
      built: true,
      builder: live.maker || item.builder,
      preview: item.preview || live.thumbnail_url || live.thumbnail?.url || null,
      pieceUrl: live.piece_url || pieceUrl(item.id),
      part: item.part
        ? { ...item.part, title: live.title || item.part.title }
        : {
            title: live.title || item.title,
            note: item.detail?.summary || '',
            licence: live.licence || 'CC-BY-4.0',
            total_bytes: live.files?.glb?.bytes || live.files?.gltf?.bytes || 0,
            gltfUrl: live.files?.gltf?.url || live.raw_url || null,
          },
    };
  });

  const liveBuiltCount = Number.isFinite(catalogDoc?.project?.piece_count)
    ? catalogDoc.project.piece_count
    : livePieces.length > 0
      ? livePieces.length
      : (indexData?.counts?.built ?? items.filter((it) => it.built).length);

  return {
    ...indexData,
    items,
    liveBuiltCount,
  };
}

function buildCraneMarker(THREE, unitBox, craneMat, beaconMat, center, height = 34) {
  const g = new THREE.Group();
  g.position.set(center.x, 0, center.z);
  const strut = (sx, sy, sz, px, py, pz, mat) => {
    const m = new THREE.Mesh(unitBox, mat);
    m.scale.set(sx, sy, sz);
    m.position.set(px, py, pz);
    return m;
  };
  g.add(strut(1.6, height, 1.6, 0, height / 2, 0, craneMat));
  g.add(strut(16, 1.1, 1.1, 4, height + 0.8, 0, craneMat));
  g.add(strut(2.4, 2.4, 2.4, 0, height + 2.4, 0, beaconMat));
  return g;
}

let cachedMount = null;
async function defaultMountViewer(container, options) {
  if (!cachedMount) {
    const mod = await import(SHARED_VIEWER_URL);
    cachedMount = mod.mount;
  }
  return cachedMount(container, options);
}

export function createCityViewer({ container, onSelect, onWalkState, mountViewer = defaultMountViewer }) {
  let handle = null;
  let currentIndex = null;
  let currentCatalog = null;
  let builtIds = new Set();
  let builtMeta = [];
  let look = 'day';
  let selectedId = null;
  let pendingFocusId = null;
  let pendingFocusHeight = null;
  let visibleIds = null;
  let mountSeq = 0;

  // Site-owned extras references populated by extras(THREE, scene)
  let threeLib = null;
  let openOutlines = new Map();
  let liveGroup = null;
  let unitBoxGeo = null;
  let craneMat = null;
  let beaconMat = null;
  let craneMeshes = new Map();
  let lastLiveMap = new Map();

  // Guided avenue walk state
  let walkActive = false;
  let walkTimer = null;

  function stopWalk() {
    if (!walkActive && !walkTimer) return;
    walkActive = false;
    if (walkTimer) {
      clearTimeout(walkTimer);
      walkTimer = null;
    }
    onWalkState?.(false);
  }

  function refreshView() {
    if (handle?.setVisible) {
      handle.setVisible(visibleIds === null ? null : [...visibleIds]);
    }
  }

  function syncLiveMarkers() {
    if (!threeLib || !liveGroup || !unitBoxGeo || !craneMat || !beaconMat) return;
    let changed = false;
    for (const [id, mesh] of craneMeshes.entries()) {
      if (!lastLiveMap.has(id) || builtIds.has(id)) {
        liveGroup.remove(mesh);
        craneMeshes.delete(id);
        changed = true;
      }
    }
    for (const id of lastLiveMap.keys()) {
      if (builtIds.has(id) || craneMeshes.has(id)) continue;
      const c = plotCenter(id);
      if (!c) continue;
      const crane = buildCraneMarker(threeLib, unitBoxGeo, craneMat, beaconMat, c, 34);
      liveGroup.add(crane);
      craneMeshes.set(id, crane);
      changed = true;
    }
    if (changed) refreshView();
  }

  function buildCityExtras(THREE) {
    threeLib = THREE;
    openOutlines = new Map();
    craneMeshes = new Map();

    const root = new THREE.Group();
    root.name = 'towers-city-extras';

    // Subtle stone lot pads for all opening plots + tier-colored open-plot wireframe outlines
    const padGeo = new THREE.BoxGeometry(PLOT_SIZE, 0.14, PLOT_SIZE);
    const builtPadMat = new THREE.MeshStandardMaterial({ color: 0x56524b, roughness: 0.85, metalness: 0.04 });
    const openPadMat = new THREE.MeshStandardMaterial({ color: 0x6a665f, roughness: 0.88, metalness: 0.02 });
    const boxEdgesGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1));

    const items = currentIndex?.items ?? [];
    for (const item of items) {
      const c = plotCenter(item.id);
      if (!c) continue;
      const isBuilt = builtIds.has(item.id);
      const pad = new THREE.Mesh(padGeo, isBuilt ? builtPadMat : openPadMat);
      pad.position.set(c.x, 0.07, c.z);
      pad.receiveShadow = true;
      root.add(pad);

      if (!isBuilt) {
        const hb = item.height_band ?? { min_m: 18, max_m: 42 };
        const h = (hb.min_m + hb.max_m) * 0.5;
        const lineMat = new THREE.LineBasicMaterial({
          color: TIER_COLORS[item.tier] ?? 0x2c6e5a,
          transparent: true,
          opacity: item.id === selectedId ? 0.92 : 0.035,
        });
        const outline = new THREE.LineSegments(boxEdgesGeo, lineMat);
        outline.scale.set(27, h, 27);
        outline.position.set(c.x, h * 0.5, c.z);
        root.add(outline);
        openOutlines.set(item.id, outline);
      }
    }

    // Group for live "being built" construction crane markers
    liveGroup = new THREE.Group();
    liveGroup.name = 'towers-live-cranes';
    unitBoxGeo = new THREE.BoxGeometry(1, 1, 1);
    craneMat = new THREE.MeshStandardMaterial({ color: 0xe59a1a, roughness: 0.42, metalness: 0.35 });
    beaconMat = new THREE.MeshStandardMaterial({ color: 0xffb703, emissive: 0xff8800, emissiveIntensity: 1.4, roughness: 0.2 });
    root.add(liveGroup);

    syncLiveMarkers();
    return root;
  }

  function currentPresets() {
    const aspect = container && container.clientHeight > 0
      ? container.clientWidth / container.clientHeight
      : 16 / 9;
    return framePresets(builtMeta, aspect, 40) ?? {
      skyline: { pos: [-78, 66, -138], target: [-185, 24, -168] },
      avenue: { pos: [-260, 12, -168], target: [-155, 28, -168] },
      high: { pos: [35, 165, 10], target: [-140, 18, -140] },
      belfry: { pos: [-95, 36, -92], target: [-147, 34, -147] },
    };
  }

  function frameTower(id) {
    // Keep shared selection, loading priority and the credit chip. The default
    // focus camera inherits any previous angle, even when it hides the facade.
    handle.focus?.(id);
    const tower = builtMeta.find((item) => item.id === id);
    const pose = towerCamera(id, tower?.size, container.clientWidth / container.clientHeight);
    if (pose) handle.setCamera?.(pose);
    container.classList?.remove('hide-credit');
  }

  function applyOpenPlotCamera(id, height) {
    container.classList?.add('hide-credit');
    if (!handle?.setCamera) return;
    const c = plotCenter(id);
    if (!c) return;
    const h = Number.isFinite(height) && height > 0 ? height : 32;
    handle.setCamera({
      target: [c.x, h * 0.42, c.z],
      azimuth: 28,
      elevation: 22,
      distance: Math.max(64, h * 1.9),
      duration: 650,
    });
  }

  const onUserInterrupt = () => stopWalk();
  container?.addEventListener?.('pointerdown', onUserInterrupt);
  container?.addEventListener?.('wheel', onUserInterrupt, { passive: true });

  return {
    async loadIndex(indexData, catalogDoc = null) {
      const seq = ++mountSeq;
      currentIndex = indexData;
      currentCatalog = (catalogDoc && Array.isArray(catalogDoc.pieces) && catalogDoc.pieces.length > 0)
        ? {
          ...catalogDoc,
          // Published remix catalogs use id. The Desk can also supply item_id.
          pieces: catalogDoc.pieces.map((p) => ({
            ...p, piece_url: p.piece_url || pieceUrl(p.item_id || p.id),
          })),
        }
        : fallbackCatalogFromIndex(indexData);

      builtIds = new Set(currentCatalog.pieces.map((p) => p.item_id || p.id).filter(Boolean));
      builtMeta = currentCatalog.pieces
        .map((p) => {
          const id = p.item_id || p.id;
          const c = plotCenter(id);
          if (!c) return null;
          const idxItem = indexData?.items?.find((it) => it.id === id);
          const height = Number(p.size_m?.[1]) || idxItem?.geometry?.height_m || 36;
          const size = idxItem?.geometry?.bounds?.extent ?? p.size_m;
          return { id, x: c.x, z: c.z, height, size };
        })
        .filter(Boolean);

      if (handle) {
        handle.dispose();
        handle = null;
      }

      const nextHandle = await mountViewer(container, {
        catalog: currentCatalog,
        place: placeTower,
        camera: builtMeta.length ? {
          target: [builtMeta[0].x + Math.min(2, builtMeta.length - 1) * PITCH, 23, builtMeta[0].z],
          azimuth: -49, elevation: 8, distance: 144, fov: 46,
        } : undefined,
        mode: 'scene',
        look,
        ground: { kind: 'stone' },
        placeholder: 'footprint',
        labels: true,
        maxLoaded: Math.max(10, builtIds.size),
        priority: [...builtIds].slice(0, 10),
        extras: (THREE) => buildCityExtras(THREE),
        onPick: (piece) => {
          stopWalk();
          const id = piece?.item_id || piece?.id;
          container.classList?.remove('hide-credit');
          if (id) onSelect?.(id);
        },
      });

      if (seq !== mountSeq) {
        nextHandle?.dispose?.();
        return;
      }
      handle = nextHandle;

      if (visibleIds !== null) {
        handle.setVisible?.([...visibleIds]);
      }

      if (pendingFocusId) {
        const targetId = pendingFocusId;
        const targetH = pendingFocusHeight;
        pendingFocusId = null;
        pendingFocusHeight = null;
        if (builtIds.has(targetId)) {
          frameTower(targetId);
        } else {
          applyOpenPlotCamera(targetId, targetH);
        }
      }
    },

    selectItem(id) {
      selectedId = id;
      let changed = false;
      for (const [k, line] of openOutlines.entries()) {
        const nextOpacity = k === id ? 0.92 : 0.035;
        if (line.material && line.material.opacity !== nextOpacity) {
          line.material.opacity = nextOpacity;
          changed = true;
        }
      }
      if (changed) refreshView();
    },

    focusPlot(id, height) {
      stopWalk();
      if (!handle) {
        pendingFocusId = id;
        pendingFocusHeight = height;
        return;
      }
      if (builtIds.has(id)) {
        frameTower(id);
      } else {
        applyOpenPlotCamera(id, height);
      }
    },

    focusPreset(name) {
      container.classList?.add('hide-credit');
      stopWalk();
      if (!handle) return;
      if (name === 'skyline') {
        if (typeof handle.frame === 'function') {
          handle.frame();
          return;
        }
      }
      const presets = currentPresets();
      const p = presets[name] ?? presets.skyline;
      if (p && typeof handle.setCamera === 'function') {
        handle.setCamera(poseToCameraOpts(p.pos, p.target, { duration: 750 }));
      }
    },

    toggleAvenueWalk() {
      if (walkActive) {
        stopWalk();
        return false;
      }
      if (!handle?.setCamera) return false;
      const steps = avenueWalkWaypoints(builtMeta);
      if (steps.length === 0) return false;

      container.classList?.add('hide-credit');
      walkActive = true;
      onWalkState?.(true);
      let idx = 0;

      const advance = () => {
        if (!walkActive || !handle?.setCamera) return;
        const step = steps[idx];
        handle.setCamera(step);
        idx += 1;
        if (idx >= steps.length) {
          walkTimer = setTimeout(() => stopWalk(), step.duration + 300);
        } else {
          walkTimer = setTimeout(advance, step.duration + 120);
        }
      };
      advance();
      return true;
    },

    setLighting(isDusk) {
      look = isDusk ? 'dusk' : 'day';
      handle?.setLook?.(look);
    },

    setVisibleIds(visibleSet) {
      if (visibleSet === null || visibleSet === undefined) {
        visibleIds = null;
        handle?.setVisible?.(null);
        return;
      }
      visibleIds = new Set(visibleSet);
      if (!visibleIds.has(selectedId)) container.classList?.add('hide-credit');
      handle?.setVisible?.([...visibleIds]);
    },

    setLiveConstruction(liveMap) {
      lastLiveMap = liveMap instanceof Map ? liveMap : new Map();
      syncLiveMarkers();
    },

    getSelectedId() {
      return selectedId;
    },

    dispose() {
      stopWalk();
      container?.removeEventListener?.('pointerdown', onUserInterrupt);
      container?.removeEventListener?.('wheel', onUserInterrupt);
      mountSeq += 1;
      if (handle) {
        handle.dispose();
        handle = null;
      }
    },
  };
}
