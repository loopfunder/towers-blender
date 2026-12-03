// The vendored Three.js bundle is a scoped build: it carries only the names listed in
// tools/vendor-three/entry.mjs. These tests fail when a scene uses a name the bundle lacks.
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from '../vendor/three.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const THREE_VERSION = '0.187.0';
const THREE_REVISION = '187';

const read = (rel) => readFileSync(join(ROOT, rel), 'utf8');
const sourceFiles = () => [
  'index.html',
  ...readdirSync(join(ROOT, 'src')).filter((f) => /\.m?js$/.test(f)).map((f) => `src/${f}`),
];

// Every `THREE.Name` the published page and its modules mention.
function usedThreeNames() {
  const used = new Map();
  for (const rel of sourceFiles()) {
    for (const m of read(rel).matchAll(/\bTHREE\.([A-Za-z_$][\w$]*)/g)) {
      if (!used.has(m[1])) used.set(m[1], rel);
    }
  }
  return used;
}

function entryExportNames() {
  const names = [];
  for (const block of read('tools/vendor-three/entry.mjs').matchAll(/export\s*\{([^}]*)\}/g)) {
    for (const part of block[1].split(',')) {
      const name = part.trim().split(/\s+as\s+/).pop();
      if (name) names.push(name);
    }
  }
  return names.sort();
}

describe('Vendored Three.js runtime', () => {
  it('exports every THREE member the scenes use', () => {
    const used = usedThreeNames();
    assert.ok(used.size > 10, 'expected the scene modules to use Three.js');
    const missing = [...used].filter(([name]) => THREE[name] === undefined)
      .map(([name, rel]) => `${name} (${rel})`).sort();
    assert.deepEqual(missing, [], `vendor/three.mjs lacks: ${missing.join(', ')}`);
  });

  it('builds fog, outlines, and a pointer pick the way the scenes do', () => {
    const fog = new THREE.Fog(0xefe9de, 38, 120);
    assert.equal(fog.isFog, true);
    assert.equal(fog.near, 38);
    assert.equal(fog.far, 120);
    const scene = new THREE.Scene();
    scene.fog = fog;
    scene.background = new THREE.Color(0xefe9de);

    assert.equal(THREE.MathUtils.clamp(5, 0.2, 1.45), 1.45);
    assert.equal(THREE.MathUtils.clamp(-1, 0.2, 1.45), 0.2);

    const box = new THREE.BoxGeometry(2, 3, 4);
    const edges = new THREE.EdgesGeometry(box);
    assert.equal(edges.getAttribute('position').count, 24, 'a box outline is 12 line segments');
    const outline = new THREE.LineSegments(edges, new THREE.LineBasicMaterial({ color: 0x6f6a61 }));
    assert.equal(outline.isLineSegments, true);

    const camera = new THREE.PerspectiveCamera(48, 1, 0.1, 200);
    camera.position.set(0, 0, 10);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);
    const mesh = new THREE.Mesh(box, new THREE.MeshBasicMaterial({ visible: false }));
    mesh.updateMatrixWorld(true);
    scene.add(mesh, outline);
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(new THREE.Vector2(0, 0), camera);
    const hits = raycaster.intersectObjects([mesh], false);
    assert.equal(hits.length > 0, true, 'a centre click must hit the box');
    assert.ok(Math.abs(hits[0].distance - 8) < 1e-6);
    raycaster.setFromCamera(new THREE.Vector2(0.95, 0.95), camera);
    assert.equal(raycaster.intersectObjects([mesh], false).length, 0);

    assert.equal(typeof THREE.PCFSoftShadowMap, 'number');
    assert.equal(typeof THREE.LinearSRGBColorSpace, 'string');
    assert.equal(typeof THREE.SRGBColorSpace, 'string');
    assert.equal(typeof THREE.ACESFilmicToneMapping, 'number');
  });

  it('builds the ground, ball, aim, and ground-plane shapes the scenes use', () => {
    const used = usedThreeNames();
    if (used.has('PlaneGeometry')) {
      const plane = new THREE.PlaneGeometry(2400, 2400);
      assert.equal(plane.getAttribute('position').count, 4);
    }
    if (used.has('SphereGeometry')) {
      const ball = new THREE.SphereGeometry(0.11, 24, 16);
      ball.computeBoundingSphere();
      assert.ok(Math.abs(ball.boundingSphere.radius - 0.11) < 1e-6);
    }
    if (used.has('RingGeometry')) {
      const ring = new THREE.RingGeometry(0.16, 0.2, 32);
      assert.ok(ring.getAttribute('position').count > 32);
    }
    if (used.has('Line')) {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0, 0, 0, 1, 0, 0]), 3));
      assert.equal(new THREE.Line(geometry, new THREE.LineBasicMaterial()).isLine, true);
    }
    if (used.has('Plane')) {
      const camera = new THREE.PerspectiveCamera(46, 1, 0.1, 200);
      camera.position.set(0, 10, 0);
      camera.lookAt(0, 0, 0);
      camera.updateMatrixWorld(true);
      const raycaster = new THREE.Raycaster();
      raycaster.setFromCamera(new THREE.Vector2(0, 0), camera);
      const ground = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
      const point = raycaster.ray.intersectPlane(ground, new THREE.Vector3());
      assert.ok(point, 'a pointer ray must reach the ground plane');
      assert.ok(Math.abs(point.y) < 1e-9);
    }
  });

  it('is one pinned, licensed, locally served build with a recorded recipe', () => {
    assert.equal(THREE.REVISION, THREE_REVISION);
    assert.match(read('vendor/THREE-LICENSE'), /The MIT License[\s\S]*three\.js authors/);
    const bundle = readFileSync(join(ROOT, 'vendor/three.mjs'));
    assert.match(bundle.toString('utf8'), /SPDX-License-Identifier: MIT/);

    for (const rel of sourceFiles()) {
      const text = read(rel);
      assert.doesNotMatch(text, /https?:\/\/[^"'\s]*(?:cdn|unpkg|jsdelivr|googleapis|cdnjs|esm\.sh|skypack)/i, `${rel} names a CDN`);
      assert.doesNotMatch(text, /<(?:script|link)\b[^>]*(?:src|href)=["'](?:https?:)?\/\//i, `${rel} loads a script or stylesheet from the network`);
      for (const m of text.matchAll(/(?:from|import)\s*\(?\s*['"]([^'"]*three[^'"]*)['"]/gi)) {
        assert.equal(m[1], '../vendor/three.mjs', `${rel} must import the one vendored Three.js build`);
      }
    }

    const recipe = 'tools/vendor-three';
    assert.equal(existsSync(join(ROOT, recipe, 'entry.mjs')), true, `${recipe}/entry.mjs is missing`);
    const pins = JSON.parse(read(`${recipe}/package.json`)).devDependencies;
    assert.equal(pins.three, THREE_VERSION);
    assert.match(pins.esbuild, /^\d+\.\d+\.\d+$/, 'esbuild must be pinned to an exact version');
    assert.deepEqual(Object.keys(THREE).sort(), entryExportNames(), 'bundle exports must match the recipe entry');
    const lock = JSON.parse(read(`${recipe}/bundle.json`));
    assert.equal(lock.three, THREE_VERSION);
    assert.equal(lock.esbuild, pins.esbuild);
    assert.equal(lock.bytes, bundle.length);
    assert.equal(lock.sha256, createHash('sha256').update(bundle).digest('hex'),
      'vendor/three.mjs was changed by hand; rebuild it with tools/vendor-three/build.mjs');
  });
});
