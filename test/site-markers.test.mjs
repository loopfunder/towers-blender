import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from '../vendor/three.mjs';
import { createSiteMarkers } from '../src/site-markers.js';

function geometriesIn(...roots) {
  const set = new Set();
  for (const root of roots) root.traverse((o) => { if (o.geometry) set.add(o.geometry); });
  return set;
}

test('cranes come and go with the live feed without leaving geometry behind', () => {
  const kit = createSiteMarkers();
  const craneMat = new THREE.MeshStandardMaterial();
  const beaconMat = new THREE.MeshStandardMaterial();
  const cranes = [];
  for (let i = 0; i < 60; i++) cranes.push(kit.craneGroup({ x: i * 30, z: 0 }, 20 + (i % 5) * 6, craneMat, beaconMat));
  const geos = geometriesIn(...cranes);
  assert.ok(geos.size <= 2, `60 cranes share ${geos.size} geometries`);
  for (const g of geos) assert.ok(kit.geometries().includes(g), 'only the kit owns crane geometry');
});

test('a crane keeps its proportions: mast as tall as asked, beacon pulsing from its own size', () => {
  const kit = createSiteMarkers();
  const crane = kit.craneGroup({ x: 10, z: -20 }, 34, new THREE.MeshStandardMaterial(), new THREE.MeshStandardMaterial());
  crane.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(crane);
  assert.ok(Math.abs(box.min.y) < 1e-6, 'the mast stands on the ground');
  assert.ok(box.max.y > 34 && box.max.y < 38, 'beacon on top of a 34 m mast');
  const { beacon, jibPivot } = crane.userData;
  assert.ok(jibPivot.isObject3D);
  beacon.scale.set(1.2, 1.2, 1.2);
  beacon.updateMatrixWorld(true);
  const b = new THREE.Box3().setFromObject(beacon);
  assert.ok(Math.abs(b.max.x - b.min.x - 1.8) < 1e-6, 'a 1.5 m beacon at pulse 1.2 is 1.8 m wide');
});

test('open plot outlines and pick boxes share geometry and stay clickable', () => {
  const kit = createSiteMarkers();
  const slots = [];
  for (let i = 0; i < 35; i++) slots.push(kit.openSlot(`p${i}`, i * 30, 0, 27, 18 + i, 27, { color: 0x2c6e5a, opacity: 0.42 }));
  const geos = geometriesIn(...slots.flatMap((s) => [s.line, s.hit]));
  assert.ok(geos.size <= 2, `35 open plots share ${geos.size} geometries`);
  const { line, hit } = slots[3];
  line.updateMatrixWorld(true);
  hit.updateMatrixWorld(true);
  const outline = new THREE.Box3().setFromObject(line);
  assert.ok(Math.abs(outline.max.y - 21) < 1e-6 && Math.abs(outline.min.y) < 1e-6);
  assert.ok(Math.abs(outline.max.x - outline.min.x - 27) < 1e-6);
  const ray = new THREE.Raycaster(new THREE.Vector3(90, 2, 100), new THREE.Vector3(0, 0, -1));
  const hits = ray.intersectObject(hit);
  assert.equal(hits[0]?.object.userData.id, 'p3');
  assert.ok(Math.abs(hits[0].point.z - 13.5) < 1e-6);
  assert.ok(Math.abs(new THREE.Box3().setFromObject(hit).max.y - 4) < 1e-6, 'the pick box is a 4 m slab');
  assert.notEqual(slots[0].line.material, slots[1].line.material, 'each outline keeps its own highlight');
});

test('disposing the kit frees the shared geometry', () => {
  const kit = createSiteMarkers();
  let disposed = 0;
  for (const g of kit.geometries()) g.addEventListener('dispose', () => { disposed += 1; });
  kit.dispose();
  assert.equal(disposed, kit.geometries().length);
});
