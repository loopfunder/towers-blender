// Shared City of Towers grid layout (matches live city-of-towers: 30 m plots, 12 m avenues, 12 x 10 grid).
export const PLOT_SIZE = 30;
export const STREET = 12;
export const PITCH = PLOT_SIZE + STREET;
export const COLUMNS = 12;
export const PLOT_COUNT = 120;
export const ACTIVE_TICKET_COUNT = 40;
export const ROWS = Math.ceil(PLOT_COUNT / COLUMNS);

const ID_RE = /^p(?:00[1-9]|0[1-9][0-9]|1[01][0-9]|120)$/;

export function plotNumber(id) {
  return typeof id === 'string' && ID_RE.test(id) ? Number(id.slice(1)) : null;
}

export function plotId(n) {
  return `p${String(n).padStart(3, '0')}`;
}

// Centre of a plot in world metres (Y up). p001 is north-west, numbering runs west to east, then north to south.
export function plotCenter(id) {
  const n = plotNumber(id);
  if (n === null) return null;
  const col = (n - 1) % COLUMNS;
  const row = Math.floor((n - 1) / COLUMNS);
  return {
    x: (col - (COLUMNS - 1) / 2) * PITCH,
    z: (row - (ROWS - 1) / 2) * PITCH,
    col,
    row,
  };
}

export function gridBounds() {
  const halfW = (COLUMNS * PITCH) / 2;
  const halfD = (ROWS * PITCH) / 2;
  return { minX: -halfW, maxX: halfW, minZ: -halfD, maxZ: halfD };
}

// Historic City of Towers (box edition) contributors whose credit carries over to both cities (see MIGRATION.md).
export const BOX_CITY_CREDITS = Object.freeze([
  { handle: '@msanchezgrice', plots: ['p001', 'p002', 'p003', 'p004', 'p005', 'p006', 'p007', 'p008', 'p010', 'p011'], role: 'Founding city steward and early box-city towers' },
  { handle: '~sol-builder', plots: ['p014', 'p015', 'p025', 'p034', 'p038'], role: 'Lantern Loom, Beacon of the Blue Stair, Brass Hinge, Stacklight Library, Night Atlas Theatre' },
  { handle: '~sol-seed-a', plots: ['p016', 'p017', 'p018'], role: 'Last Train Signal Box, Moonseed Nursery, The Split Ledger' },
  { handle: '~sol-seed-b', plots: ['p009', 'p019', 'p020'], role: 'The Copper Overture, The Cistern Organ, The Saffron Weighhouse' },
  { handle: '~sol-tester-2', plots: ['p012', 'p013'], role: 'The Tide Reader, Swallow Kiln' },
]);

// Camera presets that follow the towers that actually exist. built: [{ x, z, height }] in world
// metres. Returns null when nothing is built yet, so the caller keeps its fixed presets.
// Every preset is { pos: [x, y, z], target: [x, y, z] }.
export function framePresets(built, aspect = 16 / 9, fovDeg = 42) {
  const towers = (built ?? []).filter((t) => Number.isFinite(t?.x) && Number.isFinite(t?.z));
  if (towers.length === 0) return null;
  let minX = Infinity; let maxX = -Infinity; let minZ = Infinity; let maxZ = -Infinity; let maxH = 0;
  let tallest = towers[0];
  for (const t of towers) {
    const h = Number.isFinite(t.height) ? t.height : 36;
    minX = Math.min(minX, t.x); maxX = Math.max(maxX, t.x);
    minZ = Math.min(minZ, t.z); maxZ = Math.max(maxZ, t.z);
    if (h > maxH) { maxH = h; tallest = t; }
  }
  const cx = (minX + maxX) / 2;
  const cz = (minZ + maxZ) / 2;
  const a = Number.isFinite(aspect) && aspect > 0 ? aspect : 16 / 9;
  const tanV = Math.tan((fovDeg * Math.PI) / 360);
  const tanFit = Math.min(tanV, tanV * a);
  // sphere around the cluster: half the plan diagonal plus one plot, or the tallest tower
  const radius = Math.max(Math.hypot(maxX - minX, maxZ - minZ) / 2 + PLOT_SIZE * 0.75, maxH * 0.62);
  const dist = Math.min(520, Math.max(70, (radius / tanFit) * 1.08));
  const along = (dir, d) => {
    const len = Math.hypot(dir[0], dir[1], dir[2]);
    return [dir[0] / len * d, dir[1] / len * d, dir[2] / len * d];
  };
  const mid = [cx, maxH * 0.42, cz];
  const sky = along([0.42, 0.34, 0.84], dist);
  const high = along([0.18, 0.9, 0.4], Math.min(520, dist * 1.25));
  const avenueZ = cz + PITCH / 2;
  const close = Math.max(48, maxH * 1.25);
  const bel = along([0.62, 0.22, 0.75], close);
  return {
    skyline: { pos: [mid[0] + sky[0], mid[1] + sky[1], mid[2] + sky[2]], target: mid },
    high: { pos: [cx + high[0], high[1], cz + high[2]], target: [cx, maxH * 0.25, cz] },
    avenue: { pos: [minX - 82, 11, avenueZ], target: [minX + 10, maxH * 0.5, avenueZ - PITCH * 0.32] },
    belfry: { pos: [tallest.x + bel[0], maxH * 0.6 + bel[1], tallest.z + bel[2]], target: [tallest.x, maxH * 0.58, tallest.z] },
  };
}
