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
  const shortTitle = item.title.length > 22 ? `${item.title.slice(0, 21)}…` : item.title;
  const maxBarH = Math.round((hb.max_m / 100) * 102);
  const minBarH = Math.round((hb.min_m / 100) * 102);
  const baseY = 148;

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 180" width="240" height="180">
  <defs>
    <clipPath id="hdr"><rect x="10" y="6" width="160" height="22"/></clipPath>
  </defs>
  <rect width="240" height="180" rx="8" fill="#f5f1e8" stroke="#d8cfc0" stroke-width="1"/>
  <g clip-path="url(#hdr)">
    <text x="12" y="21" font-family="ui-sans-serif,system-ui,sans-serif" font-size="8.6" font-weight="600" fill="#23201b">${esc(item.item_id.toUpperCase())} ${esc(shortTitle)}</text>
  </g>
  <rect x="176" y="9" width="54" height="16" rx="8" fill="${pal.badge}"/>
  <text x="203" y="20" text-anchor="middle" font-family="ui-sans-serif,system-ui,sans-serif" font-size="7.5" font-weight="600" fill="#ffffff">${esc(tier.toUpperCase())}</text>
  <line x1="12" y1="30" x2="228" y2="30" stroke="#dfd7c9" stroke-width="1"/>

  <g stroke="#d7cfc0" stroke-width="0.7" stroke-dasharray="2 2">
    <line x1="18" y1="${baseY - 102}" x2="222" y2="${baseY - 102}"/>
    <line x1="18" y1="${baseY - 51}" x2="222" y2="${baseY - 51}"/>
  </g>
  <line x1="18" y1="${baseY}" x2="222" y2="${baseY}" stroke="#8c8172" stroke-width="1.3"/>

  <rect x="78" y="${baseY - maxBarH}" width="84" height="${maxBarH}" fill="${pal.fill}" stroke="${pal.stroke}" stroke-width="1.3" stroke-dasharray="${built ? 'none' : '4 3'}" rx="2"/>
  <rect x="92" y="${baseY - minBarH}" width="56" height="${minBarH}" fill="${pal.stroke}" fill-opacity="${built ? '0.28' : '0.14'}" stroke="${pal.stroke}" stroke-width="1"/>
  <polygon points="120,${baseY - maxBarH - 8} 102,${baseY - maxBarH + 6} 138,${baseY - maxBarH + 6}" fill="${pal.stroke}" fill-opacity="0.22" stroke="${pal.stroke}" stroke-width="1"/>

  <text x="18" y="${baseY - maxBarH + 4}" font-family="ui-monospace,monospace" font-size="7.5" fill="#5e564a">${hb.max_m}m</text>
  <text x="18" y="${baseY - minBarH + 4}" font-family="ui-monospace,monospace" font-size="7.5" fill="#5e564a">${hb.min_m}m</text>
  <text x="12" y="168" font-family="ui-monospace,monospace" font-size="7.8" fill="#5e564a">ROW ${center.row + 1} COL ${center.col + 1} · 30x30m LOT</text>
  <text x="228" y="168" text-anchor="end" font-family="ui-monospace,monospace" font-size="7.8" fill="${pal.badge}">${built ? 'BUILT' : 'OPEN'}</text>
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
