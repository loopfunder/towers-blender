// Construction cranes on claimed plots and the outlines (plus pick boxes) of open plots.
// They are all scaled copies of one shared unit box and its outline, so cranes can come and go
// with the live feed, and every open plot can be drawn, without allocating GPU geometry each time.
import * as THREE from '../vendor/three.mjs';

const BEACON_SIZE = 1.5;

export function createSiteMarkers() {
  const unitBox = new THREE.BoxGeometry(1, 1, 1);
  const unitOutline = new THREE.EdgesGeometry(unitBox);
  const hitMat = new THREE.MeshBasicMaterial({ visible: false });

  function box(mat, w, h, d, x, y, z) {
    const mesh = new THREE.Mesh(unitBox, mat);
    mesh.scale.set(w, h, d);
    mesh.position.set(x, y, z);
    return mesh;
  }

  // Tower crane on a plot centre: steel mast, a jib that the viewer swings, a cable and a beacon
  // that it pulses (beacon.scale is free for that: its size lives in an inner mesh).
  function craneGroup(center, height, craneMat, beaconMat) {
    const g = new THREE.Group();
    g.position.set(center.x, 0, center.z);
    g.add(box(craneMat, 1.6, height, 1.6, 6, height * 0.5, 6));
    const jibPivot = new THREE.Group();
    jibPivot.position.set(6, height, 6);
    const jib = box(craneMat, 20, 1.1, 1.1, -4, 0.5, 0);
    const cable = box(craneMat, 0.25, height * 0.45, 0.25, -11, -height * 0.22, 0);
    const beacon = new THREE.Group();
    beacon.position.set(0, 2.0, 0);
    beacon.add(box(beaconMat, BEACON_SIZE, BEACON_SIZE, BEACON_SIZE, 0, 0, 0));
    jibPivot.add(jib, cable, beacon);
    g.add(jibPivot);
    g.userData = { jibPivot, beacon, height, center };
    return g;
  }

  // Outline of an open plot (w x h x d, standing on the ground) and a 4 m pick slab under it.
  function openSlot(id, x, z, w, h, d, { color, opacity = 0.42 } = {}) {
    const line = new THREE.LineSegments(
      unitOutline,
      new THREE.LineBasicMaterial({ color, transparent: true, opacity }),
    );
    line.scale.set(w, h, d);
    line.position.set(x, h * 0.5, z);
    const hit = box(hitMat, w, 4, d, x, 2, z);
    hit.userData = { id, kind: 'open' };
    return { line, hit };
  }

  return {
    craneGroup,
    openSlot,
    geometries: () => [unitBox, unitOutline],
    dispose() {
      unitBox.dispose();
      unitOutline.dispose();
      hitMat.dispose();
    },
  };
}
