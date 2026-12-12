// Deterministic SVG blueprint thumbnail generator for all 40 City of Towers plots.
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { plotCenter } from '../src/city-grid.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const ITEMS_DIR = join(ROOT, 'desk/items');
const THUMBS_DIR = join(ROOT, 'thumbs');

const TIER_COLORS = {
  starter: { stroke: '#2c6e5a', fill: '#dff0e8', accent: '#b86d24', badge: '#2c6e5a' },
  standard: { stroke: '#9b5c22', fill: '#f8ecdc', accent: '#2c6e5a', badge: '#9b5c22' },
  showcase: { stroke: '#6f3255', fill: '#f4e6ef', accent: '#b86d24', badge: '#6f3255' },
};

function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function towerSketch(item, pal, baseY, topY) {
  const s = `${item.title} ${item.detail?.summary || ''}`.toLowerCase();
  const h = Math.max(30, baseY - topY);
  const st = pal.stroke;
  const fl = pal.fill;
  const ac = pal.accent;
  const yAt = (frac) => (baseY - h * frac).toFixed(1);

  // 1. Pagoda / Five-Eave Timber Pagoda
  if (/pagoda|eave|timber/.test(s)) {
    const tiers = [0, 0.2, 0.4, 0.6, 0.78];
    const parts = tiers.map((f, i) => {
      const w = 54 - i * 8;
      const th = h * 0.17;
      const y = baseY - h * f - th;
      const ew = w + 16;
      return `<rect x="${(120 - w / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${w}" height="${th.toFixed(1)}" fill="${fl}" stroke="${st}" stroke-width="1.1"/>`
        + `<path d="M${(120 - ew / 2).toFixed(1)},${(y + 3).toFixed(1)} Q120,${(y - 5).toFixed(1)} ${(120 + ew / 2).toFixed(1)},${(y + 3).toFixed(1)} L${(120 + w / 2).toFixed(1)},${(y + 6).toFixed(1)} L${(120 - w / 2).toFixed(1)},${(y + 6).toFixed(1)}Z" fill="${st}" fill-opacity="0.22" stroke="${st}" stroke-width="1"/>`;
    });
    return parts.join('') + `<line x1="120" y1="${topY}" x2="120" y2="${yAt(0.92)}" stroke="${ac}" stroke-width="2"/>`;
  }

  // 2. Twin Archive / Bridge / Exchange / Theatre (paired shafts linked by skybridge)
  if (/twin|archive|bridge|viaduct|gatehouse/.test(s)) {
    return `
      <rect x="78" y="${yAt(0.18)}" width="84" height="${(h * 0.18).toFixed(1)}" fill="${fl}" stroke="${st}" stroke-width="1.2"/>
      <rect x="82" y="${yAt(0.88)}" width="24" height="${(h * 0.70).toFixed(1)}" fill="${fl}" stroke="${st}" stroke-width="1.2"/>
      <rect x="134" y="${yAt(0.88)}" width="24" height="${(h * 0.70).toFixed(1)}" fill="${fl}" stroke="${st}" stroke-width="1.2"/>
      <rect x="106" y="${yAt(0.62)}" width="28" height="${(h * 0.14).toFixed(1)}" fill="${ac}" fill-opacity="0.24" stroke="${ac}" stroke-width="1.2"/>
      <path d="M106,${yAt(0.48)} Q120,${yAt(0.58)} 134,${yAt(0.48)}" fill="none" stroke="${st}" stroke-width="1.2"/>
      <polygon points="94,${topY} 82,${yAt(0.88)} 106,${yAt(0.88)}" fill="${st}" fill-opacity="0.25" stroke="${st}" stroke-width="1"/>
      <polygon points="146,${topY} 134,${yAt(0.88)} 158,${yAt(0.88)}" fill="${st}" fill-opacity="0.25" stroke="${st}" stroke-width="1"/>`;
  }

  // 3. Windmill / Tradewind / Wind Organ / Meteorological
  if (/mill|wind|organ|meteorolog/.test(s)) {
    const cx = 120, cy = Number(yAt(0.76));
    return `
      <polygon points="94,${baseY} 146,${baseY} 134,${yAt(0.84)} 106,${yAt(0.84)}" fill="${fl}" stroke="${st}" stroke-width="1.3"/>
      <path d="M106,${yAt(0.84)} Q120,${yAt(1.02)} 134,${yAt(0.84)}Z" fill="${st}" fill-opacity="0.24" stroke="${st}" stroke-width="1.1"/>
      <g stroke="${ac}" stroke-width="1.6" fill="${ac}" fill-opacity="0.22">
        <line x1="${cx}" y1="${cy}" x2="${cx - 28}" y2="${cy - 22}"/><polygon points="${cx - 8},${cy - 6} ${cx - 28},${cy - 22} ${cx - 22},${cy - 26} ${cx - 4},${cy - 10}"/>
        <line x1="${cx}" y1="${cy}" x2="${cx + 28}" y2="${cy + 22}"/><polygon points="${cx + 8},${cy + 6} ${cx + 28},${cy + 22} ${cx + 22},${cy + 26} ${cx + 4},${cy + 10}"/>
        <line x1="${cx}" y1="${cy}" x2="${cx + 22}" y2="${cy - 26}"/><polygon points="${cx + 6},${cy - 8} ${cx + 22},${cy - 26} ${cx + 26},${cy - 20} ${cx + 10},${cy - 4}"/>
        <line x1="${cx}" y1="${cy}" x2="${cx - 22}" y2="${cy + 26}"/><polygon points="${cx - 6},${cy + 8} ${cx - 22},${cy + 26} ${cx - 26},${cy + 20} ${cx - 10},${cy + 4}"/>
      </g>
      <circle cx="${cx}" cy="${cy}" r="4" fill="#fffdf8" stroke="${st}" stroke-width="1.2"/>`;
  }

  // 4. Rotunda / Dome / Choir / Bathhouse / Observatory / Glasshouse / Orangerie
  if (/rotunda|dome|choir|bathhouse|glasshouse|orangerie|conservatory|seed vault/.test(s)) {
    const r = 34;
    const dy = Number(yAt(0.55));
    return `
      <rect x="82" y="${yAt(0.55)}" width="76" height="${(h * 0.55).toFixed(1)}" rx="2" fill="${fl}" stroke="${st}" stroke-width="1.3"/>
      <path d="M${120 - r},${dy} A${r},${(h * 0.42).toFixed(1)} 0 0 1 ${120 + r},${dy}Z" fill="#fffdf8" stroke="${st}" stroke-width="1.4"/>
      <path d="M104,${dy} Q112,${yAt(0.95)} 120,${yAt(0.97)} Q128,${yAt(0.95)} 136,${dy}" fill="none" stroke="${st}" stroke-width="0.9" opacity="0.7"/>
      <circle cx="120" cy="${yAt(0.98)}" r="4" fill="${ac}" fill-opacity="0.45" stroke="${ac}" stroke-width="1"/>
      <g fill="#fffdf8" stroke="${st}" stroke-width="1">
        <path d="M92,${baseY}v-18a6,6 0 0 1 12,0v18Z"/><path d="M114,${baseY}v-20a6,6 0 0 1 12,0v20Z"/><path d="M136,${baseY}v-18a6,6 0 0 1 12,0v18Z"/>
      </g>`;
  }

  // 5. Lighthouse / Beacon / Lantern / Signal / Ferry / Tidal
  if (/lighthouse|beacon|lantern|signal|ferry|tidal/.test(s)) {
    return `
      <polygon points="98,${baseY} 142,${baseY} 131,${yAt(0.74)} 109,${yAt(0.74)}" fill="${fl}" stroke="${st}" stroke-width="1.3"/>
      <rect x="104" y="${yAt(0.76)}" width="32" height="4" rx="1" fill="${st}" fill-opacity="0.35" stroke="${st}" stroke-width="1"/>
      <rect x="109" y="${yAt(0.89)}" width="22" height="${(h * 0.13).toFixed(1)}" fill="${ac}" fill-opacity="0.32" stroke="${ac}" stroke-width="1.2"/>
      <line x1="115" y1="${yAt(0.89)}" x2="115" y2="${yAt(0.76)}" stroke="${st}" stroke-width="0.9"/>
      <line x1="125" y1="${yAt(0.89)}" x2="125" y2="${yAt(0.76)}" stroke="${st}" stroke-width="0.9"/>
      <path d="M107,${yAt(0.89)} Q120,${yAt(1.03)} 133,${yAt(0.89)}Z" fill="${st}" fill-opacity="0.28" stroke="${st}" stroke-width="1.1"/>
      <line x1="103" y1="${yAt(0.45)}" x2="137" y2="${yAt(0.45)}" stroke="${ac}" stroke-width="3" opacity="0.45"/>
      <line x1="106" y1="${yAt(0.24)}" x2="134" y2="${yAt(0.24)}" stroke="${ac}" stroke-width="3" opacity="0.45"/>`;
  }

  // 6. Fountain / Archway / Cistern / Aqueduct / Canal
  if (/fountain|archway|cistern|aqueduct|canal/.test(s)) {
    return `
      <rect x="80" y="${yAt(0.76)}" width="80" height="${(h * 0.76).toFixed(1)}" rx="2" fill="${fl}" stroke="${st}" stroke-width="1.3"/>
      <path d="M98,${baseY}V${yAt(0.42)}a22,18 0 0 1 44,0V${baseY}Z" fill="#f5f1e8" stroke="${st}" stroke-width="1.4"/>
      <rect x="76" y="${yAt(0.84)}" width="88" height="${(h * 0.10).toFixed(1)}" rx="2" fill="${st}" fill-opacity="0.22" stroke="${st}" stroke-width="1.1"/>
      <path d="M90,${yAt(0.84)} Q120,${yAt(1.02)} 150,${yAt(0.84)}Z" fill="${ac}" fill-opacity="0.24" stroke="${ac}" stroke-width="1.1"/>
      <circle cx="120" cy="${yAt(0.58)}" r="6" fill="#fffdf8" stroke="${st}" stroke-width="1"/>`;
  }

  // 7. Clock / Bell / Foundry / Sundial / Zenith / Astronomical
  if (/clock|bell|foundry|sundial|zenith|astronom|overture|maritime/.test(s)) {
    const cy = Number(yAt(0.68));
    return `
      <rect x="86" y="${yAt(0.22)}" width="68" height="${(h * 0.22).toFixed(1)}" fill="${fl}" stroke="${st}" stroke-width="1.2"/>
      <rect x="96" y="${yAt(0.80)}" width="48" height="${(h * 0.58).toFixed(1)}" fill="${fl}" stroke="${st}" stroke-width="1.3"/>
      <circle cx="120" cy="${cy}" r="12" fill="#fffdf8" stroke="${st}" stroke-width="1.4"/>
      <line x1="120" y1="${cy}" x2="120" y2="${cy - 7}" stroke="${ac}" stroke-width="1.5"/>
      <line x1="120" y1="${cy}" x2="126" y2="${cy + 3}" stroke="${ac}" stroke-width="1.5"/>
      <polygon points="120,${topY} 98,${yAt(0.80)} 142,${yAt(0.80)}" fill="${st}" fill-opacity="0.24" stroke="${st}" stroke-width="1.2"/>
      <line x1="120" y1="${Math.max(36, topY - 4)}" x2="120" y2="${topY + 4}" stroke="${ac}" stroke-width="2"/>`;
  }

  // 8. Kiln / Press / Weighhouse / Dovecote / Pneumatic / Library / Theatre / Terrace
  const tiers = [
    { w: 72, y0: 0, y1: 0.24 },
    { w: 56, y0: 0.24, y1: 0.56 },
    { w: 40, y0: 0.56, y1: 0.82 },
    { w: 22, y0: 0.82, y1: 0.94 },
  ];
  return tiers.map((t, idx) =>
    `<rect x="${120 - t.w / 2}" y="${yAt(t.y1)}" width="${t.w}" height="${(h * (t.y1 - t.y0)).toFixed(1)}" fill="${idx % 2 === 0 ? fl : '#fffdf8'}" stroke="${st}" stroke-width="1.2"/>`
  ).join('')
    + `<line x1="120" y1="${topY}" x2="120" y2="${yAt(0.94)}" stroke="${ac}" stroke-width="2"/>`
    + `<rect x="114" y="${baseY - 12}" width="12" height="12" rx="6" fill="${st}" fill-opacity="0.34"/>`
    + `<line x1="100" y1="${yAt(0.40)}" x2="140" y2="${yAt(0.40)}" stroke="${ac}" stroke-width="1.2" opacity="0.65"/>`
    + `<line x1="106" y1="${yAt(0.70)}" x2="134" y2="${yAt(0.70)}" stroke="${ac}" stroke-width="1.2" opacity="0.65"/>`;
}

function renderSvg(item, built = false) {
  const tier = item.spec?.tier ?? 'starter';
  const pal = TIER_COLORS[tier] ?? TIER_COLORS.starter;
  const hb = item.spec?.height_band ?? { min_m: 18, max_m: 42 };
  const center = plotCenter(item.item_id) ?? { row: 0, col: 0 };
  const shortTitle = item.title.length > 23 ? `${item.title.slice(0, 22)}…` : item.title;
  const maxBarH = Math.round((hb.max_m / 100) * 98);
  const minBarH = Math.round((hb.min_m / 100) * 98);
  const baseY = 148;
  const maxY = baseY - maxBarH;
  const minY = baseY - minBarH;
  const targetTop = Math.round((maxY + minY) / 2 - 4);
  const triHint = tier === 'showcase' ? '15k–45k tris' : tier === 'standard' ? '8k–25k tris' : '3k–12k tris';
  const sketch = towerSketch(item, pal, baseY, Math.max(42, targetTop));

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 180" width="240" height="180">
  <defs>
    <clipPath id="hdr"><rect x="10" y="6" width="162" height="22"/></clipPath>
    <pattern id="grid" width="12" height="12" patternUnits="userSpaceOnUse">
      <path d="M 12 0 L 0 0 0 12" fill="none" stroke="#e4dccd" stroke-width="0.6"/>
    </pattern>
  </defs>
  <rect width="240" height="180" rx="8" fill="#f5f1e8" stroke="#d8cfc0" stroke-width="1"/>
  <rect x="12" y="34" width="216" height="118" rx="4" fill="url(#grid)"/>
  <g clip-path="url(#hdr)">
    <text x="12" y="21" font-family="ui-sans-serif,system-ui,sans-serif" font-size="8.6" font-weight="600" fill="#23201b">${esc(item.item_id.toUpperCase())} ${esc(shortTitle)}</text>
  </g>
  <rect x="176" y="9" width="54" height="16" rx="8" fill="${pal.badge}"/>
  <text x="203" y="20" text-anchor="middle" font-family="ui-sans-serif,system-ui,sans-serif" font-size="7.5" font-weight="600" fill="#ffffff">${esc(tier.toUpperCase())}</text>
  <line x1="12" y1="30" x2="228" y2="30" stroke="#dfd7c9" stroke-width="1"/>

  <g stroke="#cfc6b5" stroke-width="0.7" stroke-dasharray="2 2">
    <line x1="38" y1="${maxY}" x2="218" y2="${maxY}"/>
    <line x1="38" y1="${minY}" x2="218" y2="${minY}"/>
  </g>
  <line x1="18" y1="${baseY}" x2="222" y2="${baseY}" stroke="#7e7365" stroke-width="1.4"/>
  <line x1="120" y1="38" x2="120" y2="${baseY}" stroke="${pal.stroke}" stroke-opacity="0.2" stroke-width="0.8" stroke-dasharray="3 3"/>

  <rect x="74" y="${maxY}" width="92" height="${maxBarH}" fill="none" stroke="${pal.stroke}" stroke-opacity="0.35" stroke-width="0.9" stroke-dasharray="3 3" rx="2"/>
${sketch}

  <g stroke="#6c6255" stroke-width="0.8">
    <line x1="42" y1="${maxY}" x2="42" y2="${baseY}"/>
    <line x1="39" y1="${maxY}" x2="45" y2="${maxY}"/>
    <line x1="39" y1="${minY}" x2="45" y2="${minY}"/>
    <line x1="39" y1="${baseY}" x2="45" y2="${baseY}"/>
  </g>
  <text x="36" y="${maxY + 3}" text-anchor="end" font-family="ui-monospace,monospace" font-size="7.2" fill="#5e564a">${hb.max_m}m</text>
  <text x="36" y="${minY + 3}" text-anchor="end" font-family="ui-monospace,monospace" font-size="7.2" fill="#5e564a">${hb.min_m}m</text>
  <text x="218" y="46" text-anchor="end" font-family="ui-monospace,monospace" font-size="6.8" fill="#6f6659">${esc(triHint)}</text>
  <text x="12" y="168" font-family="ui-monospace,monospace" font-size="7.6" fill="#5e564a">ROW ${center.row + 1} COL ${center.col + 1} · 30×30m LOT</text>
  <text x="228" y="168" text-anchor="end" font-family="ui-monospace,monospace" font-size="7.6" font-weight="600" fill="${pal.badge}">${built ? 'BUILT' : 'OPEN'}</text>
</svg>
`;
}

export function generateAllThumbs(root = ROOT, builtSet = new Set()) {
  const itemsDir = join(root, 'desk/items');
  const thumbsDir = join(root, 'thumbs');
  mkdirSync(thumbsDir, { recursive: true });
  const files = readdirSync(itemsDir).filter((f) => /^p\d{3}\.json$/.test(f)).sort();
  for (const file of files) {
    const item = JSON.parse(readFileSync(join(itemsDir, file), 'utf8'));
    const isBuilt = builtSet.has(item.item_id);
    // The public registry falls back to slot-*.svg even for a built tower.
    const svg = renderSvg(item, isBuilt);
    writeFileSync(join(thumbsDir, `slot-${item.item_id}.svg`), svg, 'utf8');
    if (isBuilt) writeFileSync(join(thumbsDir, `${item.item_id}.svg`), svg, 'utf8');
  }
  return files.length;
}

import { isMainModule } from './desk-check/lib/common.mjs';

if (isMainModule(import.meta)) {
  const slots = readdirSync(join(ROOT, 'parts'))
    .filter((id) => /^p\d{3}$/.test(id) && existsSync(join(ROOT, 'parts', id, 'part.gltf')));
  const n = generateAllThumbs(ROOT, new Set(slots));
  console.log(`Generated ${n} SVG thumbnails in thumbs/`);
}
