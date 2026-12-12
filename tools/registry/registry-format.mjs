// Project-owned registry formatter for City of Towers in Blender.
import { createHash } from 'node:crypto';
import { existsSync, lstatSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { computeBundleDigest, decodeUtf8, loadProject, readBaseJson } from '../desk-check/lib/common.mjs';
import { verifyPartBundle } from '../desk-check/tower-part.mjs';
import { addedCredit, credit } from './history.mjs';
import { generateAllThumbs } from '../make-thumbs.mjs';
import { BOX_CITY_CREDITS } from '../../src/city-grid.js';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const PARTS_DIR = join(ROOT, 'parts');
const INDEX_PATH = join(PARTS_DIR, 'index.json');
const SEED_AUTHOR = '~towers-seed';

const SEED_ARRIVALS = {
  p001: '2026-12-02T11:00:00Z',
  p002: '2026-12-02T11:10:00Z',
  p003: '2026-12-02T11:20:00Z',
  p013: '2026-12-02T11:30:00Z',
  p014: '2026-12-02T11:40:00Z',
  p015: '2026-12-02T11:50:00Z',
};

export { handleFrom, parseLog } from './history.mjs';

export function authorFrom(record) {
  return credit(record, loadProject(join(ROOT, 'desk/project.json')).desk_bot_id);
}

export function addedBy(relPath, cwd = ROOT) {
  return addedCredit(`parts/${relPath}`, cwd);
}

function collectBundleFiles(slotDir, prefix = '') {
  const out = [];
  for (const name of readdirSync(slotDir).sort()) {
    const abs = join(slotDir, name);
    const st = lstatSync(abs);
    if (st.isSymbolicLink() || name.startsWith('.')) continue;
    const rel = prefix ? `${prefix}/${name}` : name;
    if (st.isDirectory()) {
      out.push(...collectBundleFiles(abs, rel));
    } else if (st.isFile()) {
      const buf = readFileSync(abs);
      const decoded = decodeUtf8(buf);
      if (decoded.reason) throw new Error(`${rel}: ${decoded.reason}`);
      out.push({
        rel,
        bytes: buf.length,
        sha256: createHash('sha256').update(buf).digest('hex'),
        text: decoded.text,
      });
    }
  }
  out.sort((a, b) => Buffer.compare(Buffer.from(a.rel, 'utf8'), Buffer.from(b.rel, 'utf8')));
  return out;
}

function loadDeskCreditsMap(root) {
  const candidates = [process.env.DESK_CREDITS_PATH, join(root, 'desk/credits.json')].filter(Boolean);
  for (const p of candidates) {
    if (!existsSync(p)) continue;
    try {
      const doc = JSON.parse(readFileSync(p, 'utf8'));
      if (doc && typeof doc === 'object' && doc.items && typeof doc.items === 'object') return doc.items;
    } catch {
      // ignore unreadable fallback
    }
  }
  return {};
}

export function buildIndexData(root = ROOT, { local = false } = {}) {
  const project = loadProject(join(root, 'desk/project.json'));
  const kit = readBaseJson(join(root, 'desk/kit.json'));
  const deskCredits = loadDeskCreditsMap(root);
  const seedSet = new Set(kit.seedIds ?? []);
  const itemsDir = join(root, 'desk/items');
  const partsDir = join(root, 'parts');
  const itemFiles = readdirSync(itemsDir).filter((f) => /^p\d{3}\.json$/.test(f)).sort();

  const items = [];
  const fingerprints = [];
  const builtIds = new Set();

  for (const file of itemFiles) {
    const item = readBaseJson(join(itemsDir, file), { unsignedIntegers: false });
    const id = item.item_id;
    const slotDir = join(partsDir, id);
    const existsDir = existsSync(slotDir) && lstatSync(slotDir).isDirectory();

    let built = false;
    let builder = null;
    let arrivedAt = null;
    let part = null;
    let geometry = null;
    let shotUrl = null;

    if (existsDir) {
      const files = collectBundleFiles(slotDir);
      if (files.length > 0) {
        const bundleSha256 = computeBundleDigest(files);
        const verdict = verifyPartBundle({
          itemId: id,
          files,
          spec: item.spec,
          existingFingerprints: fingerprints,
          bundleSha256,
        });
        if (!verdict.accepted) {
          throw new Error(`parts/${id}: ${verdict.reason}`);
        }
        built = true;
        builtIds.add(id);
        fingerprints.push({ item_id: id, fingerprint: verdict.fingerprint });

        const deskMaker = deskCredits[id]?.maker;
        let author = deskMaker || (seedSet.has(id) ? SEED_AUTHOR : 'contributor');
        if (!deskMaker && !local && !seedSet.has(id)) {
          const rec = addedCredit(`parts/${id}/part.json`, root);
          const resolved = credit(rec, project.desk_bot_id);
          if (resolved) author = resolved;
        }
        builder = author;
        arrivedAt = SEED_ARRIVALS[id] ?? null;

        const photographs = [`shots/parts/${id}-${bundleSha256}.jpg`, `shots/parts/${id}.jpg`];
        shotUrl = photographs.find(path => existsSync(join(root, path))) ?? null;

        part = {
          gltfUrl: `parts/${id}/part.gltf`,
          metaUrl: `parts/${id}/part.json`,
          title: verdict.meta.title,
          // Standardise the public architectural term. The source and digest stay verbatim.
          note: verdict.meta.note?.replace(/\bwave-break\b/g, 'breakwater'),
          licence: verdict.meta.licence,
          tool: verdict.meta.tool,
          tool_version: verdict.meta.tool_version,
          bundle_sha256: bundleSha256,
          total_bytes: verdict.stats.total_bytes,
        };
        geometry = verdict.stats;
      }
    }

    items.push({
      id,
      item_id: id,
      title: item.title,
      tier: item.spec.tier,
      points: item.points,
      family: item.spec.family,
      built,
      builder,
      arrivedAt,
      plot_center: item.spec.plot_center,
      grid: item.spec.grid,
      height_band: item.spec.height_band,
      envelope: item.spec.envelope,
      preview: shotUrl ?? `thumbs/slot-${id}.svg`,
      detail: item.detail,
      part,
      geometry,
    });
  }

  const builtItems = items.filter((it) => it.built);
  const creditsMap = new Map();
  for (const it of builtItems) {
    const h = it.builder || SEED_AUTHOR;
    if (!creditsMap.has(h)) creditsMap.set(h, []);
    creditsMap.get(h).push({ id: it.id, title: it.part?.title ?? it.title });
  }

  return {
    version: 1,
    project: project.slug,
    generated_by: 'tools/registry/build-parts-index.mjs',
    counts: {
      total: items.length,
      built: builtItems.length,
      open: items.length - builtItems.length,
      city_plots_total: 120,
    },
    credits: [...creditsMap.entries()].map(([handle, towers]) => ({ handle, towers })),
    box_city_credits: BOX_CITY_CREDITS,
    items,
  };
}

export function main() {
  const local = process.argv.includes('--local');
  const index = buildIndexData(ROOT, { local });
  const builtSet = new Set(index.items.filter((i) => i.built).map((i) => i.id));
  generateAllThumbs(ROOT, builtSet);
  writeFileSync(INDEX_PATH, `${JSON.stringify(index, null, 2)}\n`, 'utf8');
  console.log(`INDEX OK: ${index.counts.built} built, ${index.counts.open} open (${index.counts.total} active plots)`);
  return index;
}
