// Deterministic SVG blueprint thumbnail generator for all 40 City of Towers plots.
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { plotCenter } from '../src/city-grid.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const ITEMS_DIR = join(ROOT, 'desk/items');
const THUMBS_DIR = join(ROOT, 'thumbs');

const TIER_COLORS = {
  starter: { stroke: '#2c6e5a', fill: '#e8f3ee', badge: '#2c6e5a' },
  standard: { stroke: '#9b5c22', fill: '#faf0e3', badge: '#9b5c22' },
  showcase: { stroke: '#6f3255', fill: '#f6ebf1', badge: '#6f3255' },
};

function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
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
  const podiumH = Math.max(14, Math.round(minBarH * 0.42));
  const shaftW = tier === 'showcase' ? 58 : tier === 'standard' ? 50 : 44;
  const shaftX = Math.round(120 - shaftW / 2);
  const podiumW = shaftW + 18;
  const podiumX = Math.round(120 - podiumW / 2);
  const crownW = Math.round(shaftW * 0.62);
  const crownX = Math.round(120 - crownW / 2);
  const crownH = Math.max(10, Math.round((maxBarH - minBarH) * 0.45));
  const midY = Math.round((minY + maxY) / 2);
  const windows = [];
  for (let wy = baseY - podiumH - 9; wy > midY + 5; wy -= 11) {
    const cols = tier === 'showcase' ? 4 : 3;
    const gap = Math.round(shaftW / (cols + 1));
    for (let c = 1; c <= cols; c++) {
      windows.push(`<rect x="${shaftX + c * gap - 3}" y="${wy}" width="6" height="6" rx="1" fill="${pal.stroke}" fill-opacity="0.22"/>`);
    }
  }
  const triHint = tier === 'showcase' ? '15k–45k tris' : tier === 'standard' ? '8k–25k tris' : '3k–12k tris';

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
  <line x1="120" y1="38" x2="120" y2="${baseY}" stroke="${pal.stroke}" stroke-opacity="0.22" stroke-width="0.8" stroke-dasharray="3 3"/>

  <rect x="76" y="${maxY}" width="88" height="${maxBarH}" fill="${pal.fill}" fill-opacity="0.55" stroke="${pal.stroke}" stroke-width="1.1" stroke-dasharray="${built ? 'none' : '4 3'}" rx="2"/>
  <rect x="${podiumX}" y="${baseY - podiumH}" width="${podiumW}" height="${podiumH}" fill="${pal.stroke}" fill-opacity="0.18" stroke="${pal.stroke}" stroke-width="1.1"/>
  <rect x="${shaftX}" y="${midY}" width="${shaftW}" height="${baseY - podiumH - midY}" fill="${pal.stroke}" fill-opacity="0.12" stroke="${pal.stroke}" stroke-width="1.1"/>
  <rect x="${crownX}" y="${Math.max(maxY + 6, midY - crownH)}" width="${crownW}" height="${Math.min(crownH, midY - maxY - 2)}" fill="${pal.stroke}" fill-opacity="0.2" stroke="${pal.stroke}" stroke-width="1"/>
  <polygon points="120,${Math.max(38, maxY - 5)} ${crownX + 2},${Math.max(maxY + 6, midY - crownH)} ${crownX + crownW - 2},${Math.max(maxY + 6, midY - crownH)}" fill="${pal.stroke}" fill-opacity="0.26" stroke="${pal.stroke}" stroke-width="1"/>
  ${windows.join('\n  ')}
  <rect x="115" y="${baseY - 10}" width="10" height="10" rx="5" fill="${pal.stroke}" fill-opacity="0.34"/>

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
    const outName = isBuilt ? `${item.item_id}.svg` : `slot-${item.item_id}.svg`;
    writeFileSync(join(thumbsDir, outName), renderSvg(item, isBuilt), 'utf8');
  }
  return files.length;
}

import { isMainModule } from './desk-check/lib/common.mjs';

if (isMainModule(import.meta)) {
  const n = generateAllThumbs(ROOT, new Set(['p001', 'p002', 'p003', 'p013', 'p014', 'p015']));
  console.log(`Generated ${n} SVG thumbnails in thumbs/`);
}
