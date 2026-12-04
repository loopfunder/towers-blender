// Interactive Three.js 3D viewer for City of Towers in Blender.
// Supports Orbit and eye-level Walk street mode along the city avenues, Day and Dusk lighting,
// clickable maker plaques, open plot lot outlines with height-band wireframes, and replay visibility.
import * as THREE from '../vendor/three.mjs';
import { detectBrowserDevice, renderCaps } from './gpu-budget.js';
import { createPieceStreamer, viewFromCamera } from './piece-streamer.js';
import { declutterPlates } from './plate-layout.js';
import { setTextureClass } from './gltf-loader.js';
import { COLUMNS, framePresets, gridBounds, PITCH, PLOT_SIZE, ROWS, plotCenter } from './city-grid.js';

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

function buildCityEnvironment(renderer, mode) {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();

  const isDusk = mode === 'dusk';
  envScene.background = new THREE.Color(isDusk ? 0x111a2b : 0x5c83ad);

  const skyDome = new THREE.Mesh(
    new THREE.SphereGeometry(32, 24, 16),
    new THREE.ShaderMaterial({
      uniforms: {
        uZenith: { value: new THREE.Color(isDusk ? 0x0b1528 : 0x2f5f99) },
        uMidSky: { value: new THREE.Color(isDusk ? 0x253858 : 0x7da4cc) },
        uHorizon: { value: new THREE.Color(isDusk ? 0xd47642 : 0xeed4b4) },
        uGround: { value: new THREE.Color(isDusk ? 0x181f2c : 0x574e44) },
      },
      vertexShader: `
        varying vec3 vDir;
        void main() {
          vDir = normalize(position);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform vec3 uZenith;
        uniform vec3 uMidSky;
        uniform vec3 uHorizon;
        uniform vec3 uGround;
        varying vec3 vDir;
        void main() {
          float y = vDir.y;
          vec3 col;
          if (y >= 0.0) {
            vec3 low = mix(uHorizon, uMidSky, smoothstep(0.0, 0.3, y));
            col = mix(low, uZenith, smoothstep(0.25, 0.9, y));
          } else {
            col = mix(uHorizon * 0.65, uGround, smoothstep(0.0, 0.45, -y));
          }
          gl_FragColor = vec4(col, 1.0);
        }
      `,
      side: THREE.BackSide,
    }),
  );
  envScene.add(skyDome);

  // Golden-hour solar disc for architectural glass, bronze, and stone specular highlights
  const sunDisc = new THREE.Mesh(
    new THREE.SphereGeometry(2.4, 16, 12),
    new THREE.MeshBasicMaterial({
      color: isDusk
        ? new THREE.Color().setRGB(4.0, 1.85, 0.85)
        : new THREE.Color().setRGB(6.4, 5.1, 3.4),
    }),
  );
  sunDisc.position.set(16, isDusk ? 5.5 : 10.5, 12);
  envScene.add(sunDisc);

  // Warm urban street / facade bounce strip on opposite azimuth
  const streetFill = new THREE.Mesh(
    new THREE.PlaneGeometry(28, 10),
    new THREE.MeshBasicMaterial({
      color: isDusk
        ? new THREE.Color().setRGB(1.35, 0.82, 0.42)
        : new THREE.Color().setRGB(1.45, 1.32, 1.15),
      side: THREE.DoubleSide,
    }),
  );
  streetFill.position.set(-16, 2, -14);
  streetFill.lookAt(0, 0, 0);
  envScene.add(streetFill);

  const rt = pmrem.fromScene(envScene, 0.04);
  envScene.traverse((obj) => {
    if (obj.isMesh) {
      obj.geometry?.dispose();
      obj.material?.dispose();
    }
  });
  pmrem.dispose();
  return rt;
}

function createCitySkyDome(sunDir) {
  const mat = new THREE.ShaderMaterial({
    uniforms: {
      uSunDir: { value: sunDir.clone().normalize() },
      uZenith: { value: new THREE.Color(0x36669c) },
      uMidSky: { value: new THREE.Color(0x88aecf) },
      uHorizon: { value: new THREE.Color(0xe3d2bc) },
      uBelow: { value: new THREE.Color(0x28394a) },
      uSunGlow: { value: new THREE.Color(0xffdba0) },
      uSunPower: { value: 0.32 },
    },
    vertexShader: `
      varying vec3 vDir;
      void main() {
        vDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uSunDir;
      uniform vec3 uZenith;
      uniform vec3 uMidSky;
      uniform vec3 uHorizon;
      uniform vec3 uBelow;
      uniform vec3 uSunGlow;
      uniform float uSunPower;
      varying vec3 vDir;
      void main() {
        vec3 d = normalize(vDir);
        float y = d.y;
        vec3 col;
        if (y >= 0.0) {
          vec3 low = mix(uHorizon, uMidSky, smoothstep(0.0, 0.32, y));
          col = mix(low, uZenith, smoothstep(0.24, 0.86, y));
        } else {
          col = mix(uHorizon * 0.72, uBelow, smoothstep(0.0, 0.32, -y));
        }
        float sunAmt = max(dot(d, uSunDir), 0.0);
        col += uSunGlow * (pow(sunAmt, 10.0) * uSunPower + pow(sunAmt, 110.0) * 0.8);
        gl_FragColor = vec4(col, 1.0);
      }
    `,
    side: THREE.BackSide,
    depthWrite: false,
  });
  return new THREE.Mesh(new THREE.SphereGeometry(1700, 32, 24), mat);
}

export function createCityViewer({ container, plateLayer, onSelect }) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xd2c8bc);
  scene.fog = new THREE.Fog(0xd8cfc2, 360, 1220);

  const camera = new THREE.PerspectiveCamera(42, 16 / 9, 0.5, 2600);
  const caps = renderCaps(detectBrowserDevice());
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(caps.pixelRatio);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.04;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  container.appendChild(renderer.domElement);

  const dayEnvRT = buildCityEnvironment(renderer, 'day');
  const duskEnvRT = buildCityEnvironment(renderer, 'dusk');
  scene.environment = dayEnvRT.texture;
  scene.environmentIntensity = 0.92;
  // tower textures are built with the same texture class the renderer made for the sky
  setTextureClass(dayEnvRT.texture.constructor);

  const hemi = new THREE.HemisphereLight(0xa9c8e8, 0x52493f, 0.58);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight(0xffe1b8, 2.85);
  sun.position.set(240, 145, 175);
  sun.castShadow = true;
  sun.shadow.mapSize.set(caps.shadowMapSize, caps.shadowMapSize);
  sun.shadow.camera.left = -280;
  sun.shadow.camera.right = 280;
  sun.shadow.camera.top = 280;
  sun.shadow.camera.bottom = -280;
  sun.shadow.camera.near = 20;
  sun.shadow.camera.far = 920;
  sun.shadow.bias = -0.00035;
  sun.shadow.normalBias = 0.08;
  sun.shadow.radius = caps.softShadows ? 2 : 1;
  scene.add(sun);

  // Subtle warm street / window bounce fill so shadowed facades keep warm architectural relief
  const streetFill = new THREE.DirectionalLight(0xffcf94, 0.44);
  streetFill.position.set(-185, 42, -165);
  scene.add(streetFill);

  const skyRim = new THREE.DirectionalLight(0x9ac0e8, 0.36);
  skyRim.position.set(-140, 180, 210);
  scene.add(skyRim);

  const skyDome = createCitySkyDome(sun.position);
  scene.add(skyDome);

  const bounds = gridBounds();
  const deckW = bounds.maxX - bounds.minX + 24;
  const deckD = bounds.maxZ - bounds.minZ + 24;
  const deck = new THREE.Mesh(
    new THREE.BoxGeometry(deckW, 1.2, deckD),
    new THREE.MeshStandardMaterial({ color: 0x31343a, roughness: 0.88, metalness: 0.06, envMapIntensity: 0.75 }),
  );
  deck.position.set(0, -0.68, 0);
  deck.receiveShadow = true;
  scene.add(deck);

  const harbor = new THREE.Mesh(
    new THREE.PlaneGeometry(2800, 2800),
    new THREE.MeshStandardMaterial({ color: 0x1a3347, roughness: 0.12, metalness: 0.24, envMapIntensity: 1.25 }),
  );
  harbor.rotation.x = -Math.PI / 2;
  harbor.position.y = -1.3;
  scene.add(harbor);

  // Grounded weathered granite lot pads for all 120 grid slots
  const padGeo = new THREE.BoxGeometry(PLOT_SIZE, 0.16, PLOT_SIZE);
  const openPadMat = new THREE.MeshStandardMaterial({ color: 0x706c64, roughness: 0.86, metalness: 0.04, envMapIntensity: 0.75 });
  const builtPadMat = new THREE.MeshStandardMaterial({ color: 0x5c5851, roughness: 0.8, metalness: 0.06, envMapIntensity: 0.8 });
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
  const plateSizes = new Map();
  const pickTargets = [];
  const keys = new Set();
  let presets = PRESETS;
  let cameraTouched = false;

  // Towers stream in and out of GPU memory by distance; far ones show a plain massing block.
  const streamer = createPieceStreamer({
    caps: { ...caps, maxAnisotropy: Math.min(caps.maxAnisotropy, renderer.capabilities.getMaxAnisotropy()) },
    proxyColor: 0xb4ab9c,
  });
  if (typeof window !== 'undefined') window.__gpuBudget = () => streamer.stats();
  const walkLook = new THREE.Vector3();

  function pickedId(obj) {
    for (let o = obj; o; o = o.parent) if (o.userData?.id) return o.userData.id;
    return null;
  }

  // A built tower: a holder group on its plot that the streamer fills with the model or a block.
  function addTower(item, c) {
    const height = item.geometry?.height_m ?? 36;
    const holder = new THREE.Group();
    holder.position.set(c.x, 0, c.z);
    holder.userData = { id: item.id, kind: 'built' };
    scene.add(holder);
    pickTargets.push(holder);
    builtGroups.set(item.id, { group: holder, center: c, height });
    plateEls.set(item.id, makePlate(item));
    const foot = item.geometry?.footprint_m;
    streamer.add({
      id: item.id,
      url: item.part.gltfUrl,
      holder,
      center: [c.x, height * 0.5, c.z],
      radius: Math.max(16, height * 0.5),
      proxySize: [(foot?.[0] ?? 22) * 0.92, height * 0.94, (foot?.[1] ?? 22) * 0.92],
    });
    return holder;
  }

  function refreshPresets() {
    const built = [...builtGroups.values()].map((e) => ({ x: e.center.x, z: e.center.z, height: e.height }));
    presets = framePresets(built, camera.aspect, camera.fov) ?? PRESETS;
  }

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
    const u = skyDome.material.uniforms;
    if (dusk) {
      scene.background.setHex(0x1b2436);
      scene.fog.color.setHex(0x1e283b);
      scene.environment = duskEnvRT.texture;
      scene.environmentIntensity = 0.82;
      u.uZenith.value.setHex(0x0b1426);
      u.uMidSky.value.setHex(0x253859);
      u.uHorizon.value.setHex(0xc46d3d);
      u.uBelow.value.setHex(0x0d1522);
      u.uSunGlow.value.setHex(0xff964a);
      u.uSunPower.value = 0.42;
      sun.position.set(260, 72, 185);
      u.uSunDir.value.copy(sun.position).normalize();
      hemi.color.setHex(0x637cb0);
      hemi.groundColor.setHex(0x28211c);
      hemi.intensity = 0.54;
      sun.color.setHex(0xff9f58);
      sun.intensity = 1.1;
      streetFill.color.setHex(0xffb468);
      streetFill.intensity = 0.62;
      skyRim.color.setHex(0x6b92cc);
      skyRim.intensity = 0.42;
      renderer.toneMappingExposure = 1.08;
    } else {
      scene.background.setHex(0xd2c8bc);
      scene.fog.color.setHex(0xd8cfc2);
      scene.environment = dayEnvRT.texture;
      scene.environmentIntensity = 0.92;
      u.uZenith.value.setHex(0x36669c);
      u.uMidSky.value.setHex(0x88aecf);
      u.uHorizon.value.setHex(0xe3d2bc);
      u.uBelow.value.setHex(0x28394a);
      u.uSunGlow.value.setHex(0xffdba0);
      u.uSunPower.value = 0.32;
      sun.position.set(240, 145, 175);
      u.uSunDir.value.copy(sun.position).normalize();
      hemi.color.setHex(0xa9c8e8);
      hemi.groundColor.setHex(0x52493f);
      hemi.intensity = 0.58;
      sun.color.setHex(0xffe1b8);
      sun.intensity = 2.85;
      streetFill.color.setHex(0xffcf94);
      streetFill.intensity = 0.44;
      skyRim.color.setHex(0x9ac0e8);
      skyRim.intensity = 0.36;
      renderer.toneMappingExposure = 1.04;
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
        if (builtGroups.has(item.id)) continue;
        const pad = padMeshes.get(item.id);
        if (pad) pad.material = builtPadMat;
        addTower(item, c);
      } else {
        const hb = item.height_band ?? { min_m: 18, max_m: 42 };
        const h = (hb.min_m + hb.max_m) * 0.5;
        const box = new THREE.BoxGeometry(27, h, 27);
        const edges = new THREE.EdgesGeometry(box);
        box.dispose();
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
    refreshPresets();
    // Open on the towers that exist, unless the visitor (or a #plot link) already moved the camera.
    if (!cameraTouched && mode === 'orbit') { focusPreset('skyline'); cameraTouched = false; }
    streamer.update(viewFromCamera(camera, target), { force: true });
    await streamer.settle();
  }

  function focusPreset(name) {
    const p = presets[name] ?? presets.skyline;
    cameraTouched = true;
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
    cameraTouched = true;
    streamer.setPinned(builtGroups.has(id) ? [id] : []);
    mode = 'orbit';
    target.set(c.x, height * 0.45, c.z);
    sphRadius = Math.max(58, height * 1.55);
    sphPhi = 1.12;
    syncCamera();
  }

  function setMode(nextMode) {
    mode = nextMode === 'walk' ? 'walk' : 'orbit';
    cameraTouched = true;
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
    cameraTouched = true;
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
      const hits = raycaster.intersectObjects(pickTargets, true);
      const id = hits.length > 0 ? pickedId(hits[0].object) : null;
      if (id) onSelect?.(id);
    }
  });

  renderer.domElement.addEventListener('wheel', (e) => {
    e.preventDefault();
    cameraTouched = true;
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

  // Live Construction Site: animated amber tower cranes + pulsing beacons on active claimed plots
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
    const holder = addTower(item, c);
    holder.scale.set(1, 0.04, 1);
    risingModels.push({ model: holder, progress: 0.04 });
    const cg = craneGroups.get(item.id);
    if (cg) { scene.remove(cg); craneGroups.delete(item.id); }
    const cp = cranePlates.get(item.id);
    if (cp) { cp.remove(); cranePlates.delete(item.id); }
    refreshPresets();
  }

  const proj = new THREE.Vector3();
  function updatePlates() {
    const w = renderer.domElement.clientWidth;
    const h = renderer.domElement.clientHeight;
    const shown = [];
    for (const [id, entry] of builtGroups.entries()) {
      const el = plateEls.get(id);
      if (!el || !entry.group.visible) continue;
      proj.set(entry.center.x, entry.height + 5, entry.center.z).project(camera);
      if (proj.z > 1 || proj.z < -1) {
        el.style.opacity = '0';
        continue;
      }
      if (!plateSizes.has(id)) plateSizes.set(id, [el.offsetWidth || 180, el.offsetHeight || 42]);
      const [pw, ph] = plateSizes.get(id);
      shown.push({ id, el, x: (proj.x * 0.5 + 0.5) * w, y: (-proj.y * 0.5 + 0.5) * h, w: pw, h: ph, depth: proj.z, pinned: id === selectedId });
    }
    const keep = declutterPlates(shown);
    for (const s of shown) {
      const on = keep.has(s.id);
      s.el.style.opacity = on ? '1' : '0';
      s.el.style.pointerEvents = on ? '' : 'none';
      if (on) s.el.style.transform = `translate(-50%, -100%) translate(${s.x.toFixed(1)}px, ${s.y.toFixed(1)}px)`;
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
    if (mode === 'orbit') {
      streamer.update(viewFromCamera(camera, target));
    } else {
      walkLook.set(walkPos.x + Math.sin(walkYaw) * 60, walkPos.y, walkPos.z + Math.cos(walkYaw) * 60);
      streamer.update(viewFromCamera(camera, walkLook));
    }
    renderer.render(scene, camera);
    updatePlates();
    raf = requestAnimationFrame(tick);
  }

  resize();
  focusPreset('skyline');
  cameraTouched = false;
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
      streamer.dispose();
      dayEnvRT.dispose();
      duskEnvRT.dispose();
      renderer.dispose();
    },
  };
}
