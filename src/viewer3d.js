// Interactive Three.js 3D viewer for City of Towers in Blender.
// Supports Orbit and eye-level Walk street mode along the city avenues, Day and Dusk lighting,
// clickable maker plaques, open plot lot outlines with height-band wireframes, and replay visibility.
import * as THREE from '../vendor/three.mjs';
import { loadPartModel } from './gltf-loader.js';
import { COLUMNS, gridBounds, PITCH, PLOT_SIZE, ROWS, plotCenter } from './city-grid.js';

const TIER_COLORS = {
  starter: 0x2c6e5a,
  standard: 0x9b5c22,
  showcase: 0x6f3255,
};

const PRESETS = {
  skyline: { pos: [-78, 66, -138], target: [-185, 24, -168] },
  avenue: { pos: [-260, 12, -168], target: [-155, 28, -168] },
  high: { pos: [35, 165, 10], target: [-140, 18, -140] },
  belfry: { pos: [-95, 36, -92], target: [-147, 34, -147] },
};

export function createCityViewer({ container, plateLayer, onSelect }) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xb8cbe0);
  scene.fog = new THREE.Fog(0xb8cbe0, 320, 1080);

  const camera = new THREE.PerspectiveCamera(42, 16 / 9, 0.5, 2400);
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.94;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  container.appendChild(renderer.domElement);

  const hemi = new THREE.HemisphereLight(0x9bb8d8, 0x3d3832, 0.44);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xffe2be, 2.65);
  sun.position.set(220, 118, 165);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.camera.left = -280;
  sun.shadow.camera.right = 280;
  sun.shadow.camera.top = 280;
  sun.shadow.camera.bottom = -280;
  sun.shadow.camera.near = 20;
  sun.shadow.camera.far = 900;
  sun.shadow.bias = -0.0004;
  scene.add(sun);

  const bounds = gridBounds();
  const deckW = bounds.maxX - bounds.minX + 24;
  const deckD = bounds.maxZ - bounds.minZ + 24;
  const deck = new THREE.Mesh(
    new THREE.BoxGeometry(deckW, 1.2, deckD),
    new THREE.MeshStandardMaterial({ color: 0x2b2e33, roughness: 0.9, metalness: 0.04 }),
  );
  deck.position.set(0, -0.68, 0);
  deck.receiveShadow = true;
  scene.add(deck);

  const harbor = new THREE.Mesh(
    new THREE.PlaneGeometry(2400, 2400),
    new THREE.MeshStandardMaterial({ color: 0x162b3a, roughness: 0.18, metalness: 0.16 }),
  );
  harbor.rotation.x = -Math.PI / 2;
  harbor.position.y = -1.3;
  scene.add(harbor);

  // Grounded weathered granite lot pads for all 120 grid slots
  const padGeo = new THREE.BoxGeometry(PLOT_SIZE, 0.16, PLOT_SIZE);
  const openPadMat = new THREE.MeshStandardMaterial({ color: 0x6b6760, roughness: 0.9 });
  const builtPadMat = new THREE.MeshStandardMaterial({ color: 0x57544f, roughness: 0.85 });
  const padMeshes = new Map();
  for (let n = 1; n <= COLUMNS * ROWS; n++) {
    const id = `p${String(n).padStart(3, '0')}`;
    const c = plotCenter(id);
    const pad = new THREE.Mesh(padGeo, openPadMat);
    pad.position.set(c.x, -0.08, c.z);
    pad.receiveShadow = true;
    pad.userData = { id, kind: 'pad' };
    scene.add(pad);
    padMeshes.set(id, pad);
  }

  let mode = 'orbit';
  let dusk = false;
  let selectedId = null;
  const target = new THREE.Vector3();
  let sphRadius;
  let sphTheta;
  let sphPhi;

  const walkPos = new THREE.Vector3(-252, 2.2, -168);
  let walkYaw = -Math.PI / 2;
  let walkPitch = 0.16;

  const builtGroups = new Map();
  const openWireframes = new Map();
  const plateEls = new Map();
  const pickTargets = [];
  const keys = new Set();

  function syncCamera() {
    if (mode === 'orbit') {
      const sinP = Math.sin(sphPhi);
      camera.position.set(
        target.x + sphRadius * sinP * Math.sin(sphTheta),
        Math.max(1.6, target.y + sphRadius * Math.cos(sphPhi)),
        target.z + sphRadius * sinP * Math.cos(sphTheta),
      );
      camera.lookAt(target);
    } else {
      camera.position.copy(walkPos);
      const look = new THREE.Vector3(
        walkPos.x + Math.sin(walkYaw) * Math.cos(walkPitch) * 20,
        walkPos.y + Math.sin(walkPitch) * 20,
        walkPos.z + Math.cos(walkYaw) * Math.cos(walkPitch) * 20,
      );
      camera.lookAt(look);
    }
  }

  function setLighting(isDusk) {
    dusk = Boolean(isDusk);
    if (dusk) {
      scene.background.setHex(0x161d2b);
      scene.fog.color.setHex(0x161d2b);
      hemi.color.setHex(0x6d82b0);
      hemi.groundColor.setHex(0x1a1e28);
      hemi.intensity = 0.55;
      sun.color.setHex(0xffb470);
      sun.intensity = 0.72;
      renderer.toneMappingExposure = 1.0;
    } else {
      scene.background.setHex(0xb8cbe0);
      scene.fog.color.setHex(0xb8cbe0);
      hemi.color.setHex(0x9bb8d8);
      hemi.groundColor.setHex(0x3d3832);
      hemi.intensity = 0.44;
      sun.color.setHex(0xffe2be);
      sun.intensity = 2.65;
      renderer.toneMappingExposure = 0.94;
    }
  }

  function resize() {
    const w = Math.max(320, container.clientWidth);
    const h = Math.max(320, container.clientHeight);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
  }

  function makePlate(item) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'maker-plate';
    btn.dataset.id = item.id;
    const titleSpan = document.createElement('span');
    titleSpan.className = 'plate-title';
    titleSpan.textContent = `${item.id.toUpperCase()} · ${item.part?.title ?? item.title}`;
    const makerSpan = document.createElement('span');
    makerSpan.className = 'plate-maker';
    makerSpan.textContent = item.builder ? `by ${item.builder}` : 'Seed';
    btn.append(titleSpan, makerSpan);
    btn.classList.toggle('is-selected', item.id === selectedId);
    btn.addEventListener('click', () => onSelect?.(item.id));
    plateLayer.appendChild(btn);
    return btn;
  }

  function selectItem(id) {
    selectedId = id;
    for (const [k, el] of plateEls.entries()) {
      el.classList.toggle('is-selected', k === id);
    }
    for (const [k, wf] of openWireframes.entries()) {
      wf.material.opacity = k === id ? 0.92 : 0.42;
    }
  }

  async function loadIndex(index) {
    for (const item of index.items) {
      const c = plotCenter(item.id);
      if (!c) continue;
      if (item.built && item.part?.gltfUrl) {
        const pad = padMeshes.get(item.id);
        if (pad) pad.material = builtPadMat;
        try {
          const model = await loadPartModel(item.part.gltfUrl);
          model.position.set(c.x, 0, c.z);
          model.userData = { id: item.id, kind: 'built' };
          model.traverse((obj) => {
            if (obj.isMesh) {
              obj.userData = { id: item.id, kind: 'built' };
              pickTargets.push(obj);
            }
          });
          scene.add(model);
          builtGroups.set(item.id, { group: model, center: c, height: item.geometry?.height_m ?? 36 });
          plateEls.set(item.id, makePlate(item));
        } catch (err) {
          console.error(`Failed loading ${item.id}:`, err);
        }
      } else {
        const hb = item.height_band ?? { min_m: 18, max_m: 42 };
        const h = (hb.min_m + hb.max_m) * 0.5;
        const box = new THREE.BoxGeometry(27, h, 27);
        const edges = new THREE.EdgesGeometry(box);
        const mat = new THREE.LineBasicMaterial({
          color: TIER_COLORS[item.tier] ?? 0x2c6e5a,
          transparent: true,
          opacity: item.id === selectedId ? 0.92 : 0.42,
        });
        const line = new THREE.LineSegments(edges, mat);
        line.position.set(c.x, h * 0.5, c.z);
        scene.add(line);
        openWireframes.set(item.id, line);

        const hit = new THREE.Mesh(
          new THREE.BoxGeometry(27, 4, 27),
          new THREE.MeshBasicMaterial({ visible: false }),
        );
        hit.position.set(c.x, 2, c.z);
        hit.userData = { id: item.id, kind: 'open' };
        scene.add(hit);
        pickTargets.push(hit);
      }
    }
  }

  function focusPreset(name) {
    const p = PRESETS[name] ?? PRESETS.skyline;
    mode = 'orbit';
    target.set(...p.target);
    const off = new THREE.Vector3(...p.pos).sub(target);
    sphRadius = off.length();
    sphTheta = Math.atan2(off.x, off.z);
    sphPhi = Math.acos(THREE.MathUtils.clamp(off.y / sphRadius, -0.98, 0.98));
    syncCamera();
  }

  function focusPlot(id, height = builtGroups.get(id)?.height ?? 30) {
    const c = plotCenter(id);
    if (!c) return;
    mode = 'orbit';
    target.set(c.x, height * 0.45, c.z);
    sphRadius = Math.max(58, height * 1.55);
    sphPhi = 1.12;
    syncCamera();
  }

  function setMode(nextMode) {
    mode = nextMode === 'walk' ? 'walk' : 'orbit';
    if (mode === 'walk') {
      walkPos.set(-252, 2.2, -168);
      walkYaw = Math.PI * 0.45;
      walkPitch = 0.14;
    }
    syncCamera();
  }

  function setVisibleIds(visibleSet) {
    for (const [id, entry] of builtGroups.entries()) {
      const show = !visibleSet || visibleSet.has(id);
      entry.group.visible = show;
      const plate = plateEls.get(id);
      if (plate) plate.style.display = show ? '' : 'none';
    }
  }

  function stepWalk(forward, strafe) {
    const fwdX = Math.sin(walkYaw);
    const fwdZ = Math.cos(walkYaw);
    const rightX = Math.cos(walkYaw);
    const rightZ = -Math.sin(walkYaw);
    walkPos.x = THREE.MathUtils.clamp(walkPos.x + fwdX * forward + rightX * strafe, bounds.minX + 6, bounds.maxX - 6);
    walkPos.z = THREE.MathUtils.clamp(walkPos.z + fwdZ * forward + rightZ * strafe, bounds.minZ + 6, bounds.maxZ - 6);
    syncCamera();
  }

  // Pointer orbit / look + click picking
  let dragging = false;
  let moved = false;
  let lastX = 0;
  let lastY = 0;
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();

  renderer.domElement.addEventListener('pointerdown', (e) => {
    dragging = true;
    moved = false;
    lastX = e.clientX;
    lastY = e.clientY;
    renderer.domElement.setPointerCapture(e.pointerId);
  });

  renderer.domElement.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    if (Math.hypot(dx, dy) > 3) moved = true;
    lastX = e.clientX;
    lastY = e.clientY;
    if (mode === 'orbit') {
      sphTheta -= dx * 0.006;
      sphPhi = THREE.MathUtils.clamp(sphPhi - dy * 0.005, 0.18, Math.PI * 0.48);
    } else {
      walkYaw -= dx * 0.005;
      walkPitch = THREE.MathUtils.clamp(walkPitch - dy * 0.004, -0.45, 0.85);
    }
    syncCamera();
  });

  renderer.domElement.addEventListener('pointerup', (e) => {
    dragging = false;
    if (!moved) {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickTargets, false);
      if (hits.length > 0 && hits[0].object.userData?.id) {
        onSelect?.(hits[0].object.userData.id);
      }
    }
  });

  renderer.domElement.addEventListener('wheel', (e) => {
    e.preventDefault();
    if (mode === 'orbit') {
      sphRadius = THREE.MathUtils.clamp(sphRadius * (1 + e.deltaY * 0.0012), 28, 520);
      syncCamera();
    } else {
      stepWalk(-Math.sign(e.deltaY) * 6, 0);
    }
  }, { passive: false });

  window.addEventListener('keydown', (e) => {
    if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
    keys.add(e.code);
  });
  window.addEventListener('keyup', (e) => keys.delete(e.code));
  window.addEventListener('resize', resize);

  // Tier 1 Live Construction Site: animated amber tower cranes + pulsing beacons on active claimed plots
  const craneGroups = new Map();
  const cranePlates = new Map();
  const risingModels = [];
  const craneMat = new THREE.MeshStandardMaterial({ color: 0xe59a1a, roughness: 0.42, metalness: 0.35 });
  const beaconMat = new THREE.MeshStandardMaterial({ color: 0xffb703, emissive: 0xff8800, emissiveIntensity: 1.4, roughness: 0.2 });

  function makeCraneGroup(center, height = 34) {
    const g = new THREE.Group();
    g.position.set(center.x, 0, center.z);
    // Vertical steel lattice mast
    const mast = new THREE.Mesh(new THREE.BoxGeometry(1.6, height, 1.6), craneMat);
    mast.position.set(6, height * 0.5, 6);
    g.add(mast);
    // Rotating horizontal jib boom + counter-jib
    const jibPivot = new THREE.Group();
    jibPivot.position.set(6, height, 6);
    const jib = new THREE.Mesh(new THREE.BoxGeometry(20, 1.1, 1.1), craneMat);
    jib.position.set(-4, 0.5, 0);
    const cable = new THREE.Mesh(new THREE.BoxGeometry(0.25, height * 0.45, 0.25), craneMat);
    cable.position.set(-11, -height * 0.22, 0);
    const beacon = new THREE.Mesh(new THREE.BoxGeometry(1.5, 1.5, 1.5), beaconMat);
    beacon.position.set(0, 2.0, 0);
    jibPivot.add(jib, cable, beacon);
    g.add(jibPivot);
    g.userData = { jibPivot, beacon, height, center };
    return g;
  }

  function setLiveConstruction(liveMap) {
    const active = liveMap instanceof Map ? liveMap : new Map();
    for (const [id, cg] of craneGroups.entries()) {
      if (!active.has(id) || builtGroups.has(id)) {
        scene.remove(cg);
        craneGroups.delete(id);
        const pel = cranePlates.get(id);
        if (pel) { pel.remove(); cranePlates.delete(id); }
      }
    }
    for (const [id, info] of active.entries()) {
      if (builtGroups.has(id) || craneGroups.has(id)) continue;
      const c = plotCenter(id);
      if (!c) continue;
      const cg = makeCraneGroup(c, 34);
      scene.add(cg);
      craneGroups.set(id, cg);
      const badge = document.createElement('div');
      badge.className = 'plate is-live';
      const strong = document.createElement('strong');
      strong.textContent = `${id.toUpperCase()} · Building now`;
      const span = document.createElement('span');
      span.textContent = typeof info === 'string' ? info : (info?.handle || 'Agent active');
      badge.append(strong, span);
      plateLayer.appendChild(badge);
      cranePlates.set(id, badge);
    }
  }

  async function installLivePiece(item) {
    if (!item || !item.id || builtGroups.has(item.id) || !item.part?.gltfUrl) return;
    const c = plotCenter(item.id);
    if (!c) return;
    try {
      const model = await loadPartModel(item.part.gltfUrl);
      model.position.set(c.x, 0, c.z);
      model.scale.set(1, 0.04, 1);
      model.userData = { id: item.id, kind: 'built' };
      scene.add(model);
      builtGroups.set(item.id, { group: model, center: c, height: item.geometry?.height_m ?? 36 });
      plateEls.set(item.id, makePlate(item));
      risingModels.push({ model, progress: 0.04 });
      const cg = craneGroups.get(item.id);
      if (cg) { scene.remove(cg); craneGroups.delete(item.id); }
      const cp = cranePlates.get(item.id);
      if (cp) { cp.remove(); cranePlates.delete(item.id); }
    } catch (err) {
      console.error('Live piece install failed:', err);
    }
  }

  const proj = new THREE.Vector3();
  function updatePlates() {
    const w = renderer.domElement.clientWidth;
    const h = renderer.domElement.clientHeight;
    for (const [id, entry] of builtGroups.entries()) {
      const el = plateEls.get(id);
      if (!el || !entry.group.visible) continue;
      proj.set(entry.center.x, entry.height + 5, entry.center.z).project(camera);
      if (proj.z > 1 || proj.z < -1) {
        el.style.opacity = '0';
        continue;
      }
      const x = (proj.x * 0.5 + 0.5) * w;
      const y = (-proj.y * 0.5 + 0.5) * h;
      el.style.opacity = '1';
      el.style.transform = `translate(-50%, -100%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
    for (const [id, cg] of craneGroups.entries()) {
      const el = cranePlates.get(id);
      if (!el) continue;
      proj.set(cg.userData.center.x, cg.userData.height + 6, cg.userData.center.z).project(camera);
      if (proj.z > 1 || proj.z < -1) { el.style.opacity = '0'; continue; }
      const x = (proj.x * 0.5 + 0.5) * w;
      const y = (-proj.y * 0.5 + 0.5) * h;
      el.style.opacity = '1';
      el.style.transform = `translate(-50%, -100%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
  }

    for (const [id, cg] of craneGroups.entries()) {
      const el = cranePlates.get(id);
      if (!el) continue;
      proj.set(cg.userData.center.x, cg.userData.height + 6, cg.userData.center.z).project(camera);
      if (proj.z > 1 || proj.z < -1) { el.style.opacity = '0'; continue; }
      const x = (proj.x * 0.5 + 0.5) * w;
      const y = (-proj.y * 0.5 + 0.5) * h;
      el.style.opacity = '1';
      el.style.transform = `translate(-50%, -100%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
  let raf = 0;
  function tick() {
    if (mode === 'walk') {
      const spd = 1.4;
      if (keys.has('KeyW') || keys.has('ArrowUp')) stepWalk(spd, 0);
      if (keys.has('KeyS') || keys.has('ArrowDown')) stepWalk(-spd, 0);
      if (keys.has('KeyA') || keys.has('ArrowLeft')) stepWalk(0, -spd);
      if (keys.has('KeyD') || keys.has('ArrowRight')) stepWalk(0, spd);
    }
    const nowSec = performance.now() * 0.001;
    for (const cg of craneGroups.values()) {
      cg.userData.jibPivot.rotation.y = Math.sin(nowSec * 0.45) * 0.85;
      const pulse = 0.85 + 0.35 * Math.sin(nowSec * 4.0);
      cg.userData.beacon.scale.set(pulse, pulse, pulse);
    }
    for (let i = risingModels.length - 1; i >= 0; i--) {
      const r = risingModels[i];
      r.progress = Math.min(1, r.progress + 0.03);
      r.model.scale.set(1, r.progress, 1);
      if (r.progress >= 1) risingModels.splice(i, 1);
    }
    renderer.render(scene, camera);
    updatePlates();
    raf = requestAnimationFrame(tick);
  }

  resize();
  focusPreset('skyline');
  tick();

  return {
    loadIndex,
    focusPreset,
    focusPlot,
    setMode,
    setLighting,
    setVisibleIds,
    selectItem,
    stepWalk,
    setLiveConstruction,
    installLivePiece,
    dispose() {
      cancelAnimationFrame(raf);
      renderer.dispose();
    },
  };
}
