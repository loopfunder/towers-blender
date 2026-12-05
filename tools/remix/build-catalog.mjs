// Build catalog.json: one deterministic list of every built piece and where to fetch it.
//
//   node tools/registry/build-<catalog>-index.mjs      (first: refreshes <catalog>/index.json)
//   node tools/remix/build-formats.mjs --out _site
//   node tools/remix/build-catalog.mjs --site _site --out _site/catalog.json
//
// Options: --index <path> (default <catalog>/index.json), --commit <sha> (default git HEAD),
// --base <url> (default the Pages site), --served gltf,glb (formats the site serves),
// --check (exit 1 if --out differs from what would be written).
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { pieceIds } from './build-formats.mjs';
import {
  CATALOG_DIR, COMPANION_FILES, creditRequired, findThumbnail, gitCommit, GLTF_FILE, GLTF_STEM, isMainModule,
  LICENCE, licenceUrl, META_FILE, PROJECT, PROJECT_SLUG, PROJECT_TITLE, REPO_URL, resolveMakerFromGit,
  resolveMakerFromMeta, round, sceneBounds, sha256, SITE_BASE, stableStringify,
} from './lib.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));

export const FORMATS = {
  gltf: { media_type: 'model/gltf+json', note: 'glTF 2.0 JSON, buffers and textures embedded as base64 data URIs' },
  glb: { media_type: 'model/gltf-binary', note: 'the same glTF 2.0 content packed into one binary file' },
  usdz: { media_type: 'model/vnd.usdz+zip', note: 'Universal Scene Description for Apple platforms (RealityKit, SceneKit, Quick Look), textures packed inside' },
};

export const CREDIT_LINE = LICENCE.credit_line;

// A credit line for one piece. CC-BY pieces carry the licence link the licence asks for.
export function pieceCredit({ title, maker, licence }) {
  const url = creditRequired(licence) ? licenceUrl(licence) : undefined;
  return `${title} by ${maker ?? 'Loopfunder contributors'}, ${PROJECT_TITLE}, ${licence}${url ? ` (${url})` : ''}`;
}

export const CONVENTIONS = PROJECT.grounded
  ? { units: 'metres', up_axis: '+Y', ground: 'base rests on Y = 0', origin: 'centred on X = 0, Z = 0' }
  : { units: 'metres', up_axis: '+Y', placement: 'as modelled: each piece keeps its own position; size_m is its bounding size' };

// Without a registry index, list what is on disk and resolve makers from piece metadata or git history.
export function indexFromDisk(root) {
  const builtIds = pieceIds(root);
  const items = builtIds.map((id) => {
    const metaPath = join(root, CATALOG_DIR, id, META_FILE);
    let meta = null;
    try { meta = existsSync(metaPath) ? JSON.parse(readFileSync(metaPath, 'utf8')) : null; } catch { meta = null; }
    const builder = resolveMakerFromMeta(meta) ?? resolveMakerFromGit(root, `${CATALOG_DIR}/${id}/${GLTF_FILE}`);
    return { id, built: true, builder };
  });
  const deskItemsDir = join(root, 'desk/items');
  const totalSlots = existsSync(deskItemsDir)
    ? readdirSync(deskItemsDir).filter((n) => n.endsWith('.json')).length
    : items.length;
  return { items, counts: { total: Math.max(totalSlots, items.length) } };
}

function fileEntry(path, abs, served, baseUrl) {
  const buf = readFileSync(abs);
  return { path, url: served ? `${baseUrl}${path}` : undefined, bytes: buf.length, sha256: sha256(buf) };
}

export function buildCatalog({ root = ROOT, index, siteDir, commit, baseUrl = SITE_BASE, served = ['gltf', 'glb'], releaseRoot }) {
  if (!index) throw new Error('index is required');
  if (!/^[0-9a-f]{40}$/.test(commit ?? '')) throw new Error('commit must be a full 40-character sha');
  const built = index.items.filter((item) => item.built).sort((a, b) => (a.id < b.id ? -1 : 1));
  const onDisk = pieceIds(root);
  const listed = built.map((item) => item.id);
  if (onDisk.join(',') !== listed.join(',')) {
    throw new Error(`${CATALOG_DIR}/index.json is stale (lists ${listed.length} built, ${CATALOG_DIR}/ holds ${onDisk.length}): rebuild it with the project's registry first`);
  }

  const allExtensions = new Set();
  const pieces = built.map((item) => {
    const meta = JSON.parse(readFileSync(join(root, CATALOG_DIR, item.id, META_FILE), 'utf8'));
    const gltf = JSON.parse(readFileSync(join(root, CATALOG_DIR, item.id, GLTF_FILE), 'utf8'));
    const bounds = sceneBounds(gltf);
    const pieceExtensions = [...new Set((Array.isArray(gltf.extensionsUsed) ? gltf.extensionsUsed : []).filter((e) => typeof e === 'string' && e.trim()))].sort();
    for (const ext of pieceExtensions) allExtensions.add(ext);
    const files = {};
    for (const fmt of Object.keys(FORMATS)) {
      const path = `${CATALOG_DIR}/${item.id}/${GLTF_STEM}.${fmt}`;
      const candidates = [siteDir && join(siteDir, path), fmt === 'gltf' && join(root, path)].filter(Boolean);
      const abs = candidates.find((p) => existsSync(p));
      if (abs) files[fmt] = fileEntry(path, abs, served.includes(fmt), baseUrl);
    }
    if (!files.gltf || !files.glb) throw new Error(`${item.id}: missing ${files.gltf ? `${GLTF_STEM}.glb (run build-formats first)` : GLTF_FILE}`);
    const companionFiles = {};
    for (const cf of COMPANION_FILES) {
      const rel = `${CATALOG_DIR}/${item.id}/${cf}`;
      const abs = [siteDir && join(siteDir, rel), join(root, rel)].filter(Boolean).find((p) => existsSync(p));
      if (abs) {
        const servedCompanion = Boolean(siteDir && existsSync(join(siteDir, rel)));
        companionFiles[cf] = fileEntry(rel, abs, servedCompanion, baseUrl);
      }
    }
    const photo = findThumbnail({ root, siteDir, id: item.id, preview: item.preview, baseUrl });
    const maker = item.builder ?? null;
    return {
      id: item.id,
      title: meta.title,
      note: meta.note,
      category: item.category,
      maker,
      licence: meta.licence,
      credit: pieceCredit({ title: meta.title, maker, licence: meta.licence }),
      credit_required: creditRequired(meta.licence),
      size_m: bounds.size.map((v) => round(v)),
      triangles: item.geometry?.triangles,
      tool: meta.tool ? [meta.tool, meta.tool_version].filter(Boolean).join(' ') : undefined,
      extensions_used: pieceExtensions.length ? pieceExtensions : undefined,
      files,
      companion_files: Object.keys(companionFiles).length ? companionFiles : undefined,
      thumbnail: photo,
    };
  });

  // Fail closed: a format is served only when EVERY built piece actually has that file.
  const formats = {};
  for (const [fmt, info] of Object.entries(FORMATS)) {
    const anyPresent = pieces.some((p) => Boolean(p.files[fmt]));
    const allPresent = pieces.length > 0 && pieces.every((p) => Boolean(p.files[fmt]));
    const isServed = allPresent && served.includes(fmt);
    formats[fmt] = { ...info, served: isServed, present: anyPresent };
    if (anyPresent && !isServed) {
      formats[fmt].where = 'in the release zip only, at the listed path';
      for (const piece of pieces) {
        if (piece.files[fmt]) piece.files[fmt].url = undefined;
      }
    }
  }

  return {
    schema: 'loopfunder-catalog-v1',
    project: { slug: PROJECT_SLUG, title: PROJECT_TITLE, site: baseUrl },
    commit,
    base_url: baseUrl,
    release_root: releaseRoot,
    licence: {
      assets: LICENCE.assets,
      code: LICENCE.code,
      credit: LICENCE.credit,
      summary: LICENCE.summary,
      credit_line: CREDIT_LINE,
    },
    conventions: CONVENTIONS,
    extensions_used: [...allExtensions].sort(),
    counts: { pieces: pieces.length, slots: index.counts?.total ?? index.items.length },
    formats,
    links: {
      catalog: `${baseUrl}catalog.json`,
      use: `${baseUrl}use.txt`,
      release: `${REPO_URL}/releases/latest`,
      repo: REPO_URL,
      issues: `${REPO_URL}/issues/new`,
    },
    pieces,
  };
}

export const catalogText = (catalog) => stableStringify(catalog);

// `<catalog>/index.json` built with --local (or from a shallow clone) credits every piece to the
// placeholder "contributor" instead of the maker's handle. Return the ids that carry it.
export const PLACEHOLDER_MAKERS = new Set(['contributor', null, undefined, '']);
export function placeholderMakers(catalog) {
  return catalog.pieces.filter((p) => PLACEHOLDER_MAKERS.has(p.maker)).map((p) => p.id).sort();
}

export function warnPlaceholderMakers(catalog) {
  const ids = placeholderMakers(catalog);
  if (ids.length === 0) return;
  const text = `MAKERS MISSING: ${ids.join(', ')} credited to a placeholder, not a handle. ` +
    `Rebuild ${CATALOG_DIR}/index.json with the project's registry (no --local) in a full git clone.`;
  console.error(process.env.GITHUB_ACTIONS ? `::warning::${text}` : `\n*** ${text} ***\n`);
}

if (isMainModule(import.meta.url)) {
  const argv = process.argv.slice(2);
  const opt = (name, fallback) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : fallback; };
  try {
    const indexPath = resolve(opt('--index', join(ROOT, CATALOG_DIR, 'index.json')));
    const index = existsSync(indexPath) ? JSON.parse(readFileSync(indexPath, 'utf8')) : indexFromDisk(ROOT);
    const out = resolve(opt('--out', join(ROOT, 'catalog.json')));
    const catalog = buildCatalog({
      index,
      siteDir: resolve(opt('--site', join(ROOT, 'dist/formats'))),
      commit: opt('--commit') ?? gitCommit(ROOT),
      baseUrl: opt('--base', SITE_BASE),
      served: opt('--served', 'gltf,glb').split(','),
    });
    warnPlaceholderMakers(catalog);
    const text = catalogText(catalog);
    if (argv.includes('--check')) {
      const current = existsSync(out) ? readFileSync(out, 'utf8') : '';
      if (current !== text) throw new Error(`${out} is not current: rebuild it`);
      console.log(`CATALOG CURRENT: ${out}`);
    } else {
      writeFileSync(out, text);
      console.log(`CATALOG OK: ${JSON.parse(text).counts.pieces} pieces into ${out}`);
    }
  } catch (error) {
    console.error(`CATALOG FAILED: ${error.message}`);
    process.exitCode = 1;
  }
}
