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
