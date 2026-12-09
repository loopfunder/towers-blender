// Render missing Cycles JPEG thumbnails for built pieces into a site-shaped folder (or repo root).
//
//   node tools/remix/build-thumbs.mjs --site _site --blender "$BLENDER_BIN"
//   node tools/remix/build-thumbs.mjs --site _site --dir thumbs --blender "$BLENDER_BIN"
//   node tools/remix/build-thumbs.mjs --site . --blender /opt/homebrew/bin/blender --force
//
// Skips any piece that already has a raster thumbnail (JPEG/PNG/WebP) unless --force is passed.
// When <site>/parts/index.json exists, updates preview paths for any newly rendered pieces so
// both catalog.json and the live site index point at the freshly rendered .jpg thumbnails.
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { pieceIds } from './build-formats.mjs';
import { CATALOG_DIR, findThumbnail, GLTF_FILE, isMainModule } from './lib.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const HERE = fileURLToPath(new URL('./', import.meta.url));

function isRasterThumbnail(thumb) {
  return Boolean(thumb && typeof thumb.media_type === 'string' && thumb.media_type.startsWith('image/') && thumb.media_type !== 'image/svg+xml');
}

function assertValidJpeg(path) {
  const buf = readFileSync(path);
  if (buf.length < 1024 || buf[0] !== 0xff || buf[1] !== 0xd8) {
    throw new Error(`${path}: rendered file is not a valid JPEG (${buf.length} bytes)`);
  }
  return buf.length;
}

function renderOne({ blender, src, dst, width, height, samples }) {
  const args = [
    '-b', '--factory-startup', '--disable-autoexec', '-noaudio', '--python-exit-code', '1',
    '--python', join(HERE, 'render_thumb.py'),
    '--', resolve(src), resolve(dst),
    '--width', String(width),
    '--height', String(height),
    '--samples', String(samples),
  ];
  const run = spawnSync(blender, args, { encoding: 'utf8', maxBuffer: 64 << 20, timeout: 10 * 60_000 });
  if (run.error) throw new Error(`could not run Blender (${blender}): ${run.error.message}`);
  const out = `${run.stdout}\n${run.stderr}`;
  if (run.status !== 0 || /Traceback|^Error:/m.test(out)) {
    throw new Error(`Blender thumbnail render failed for ${src}:\n${out.slice(-2000)}`);
  }
  return assertValidJpeg(dst);
}

function patchSiteIndex(siteDir, renderedMap) {
  if (!siteDir || renderedMap.size === 0) return;
  const idxPath = join(siteDir, CATALOG_DIR, 'index.json');
  if (!existsSync(idxPath)) return;
  let doc;
  try {
    doc = JSON.parse(readFileSync(idxPath, 'utf8'));
  } catch {
    return;
  }
  const list = Array.isArray(doc.items) ? doc.items : Array.isArray(doc.slots) ? doc.slots : null;
  if (!list) return;
  let changed = false;
  for (const item of list) {
    const rel = renderedMap.get(item.id);
    if (!rel) continue;
    if (item.preview !== rel) {
      item.preview = rel;
      changed = true;
    }
    if (item.detail && typeof item.detail === 'object' && item.detail.preview !== rel) {
      item.detail.preview = rel;
      changed = true;
    }
  }
  if (changed) {
    writeFileSync(idxPath, `${JSON.stringify(doc, null, 2)}\n`, 'utf8');
  }
}

export function buildThumbs({
  root = ROOT,
  siteDir,
  outSubdir = 'shots/parts',
  ids = pieceIds(root),
  blender = process.env.BLENDER ?? 'blender',
  width = 800,
  height = 600,
  samples = 32,
  force = false,
  log = () => {},
} = {}) {
  if (!siteDir) throw new Error('siteDir is required');
  const rendered = [];
  const skipped = [];
  const renderedMap = new Map();

  for (const id of ids) {
    const existing = force ? null : findThumbnail({ root, siteDir, id });
    if (isRasterThumbnail(existing)) {
      skipped.push({ id, path: existing.path });
      continue;
    }
    const src = join(root, CATALOG_DIR, id, GLTF_FILE);
    const rel = `${outSubdir.replace(/^\/+|\/+$/g, '')}/${id}.jpg`;
    const dst = join(siteDir, rel);
    mkdirSync(join(siteDir, outSubdir), { recursive: true });
    const bytes = renderOne({ blender, src, dst, width, height, samples });
    rendered.push({ id, path: rel, bytes });
    renderedMap.set(id, rel);
    log(`${id}: rendered ${relative(process.cwd(), dst)} (${bytes} bytes)`);
  }

  patchSiteIndex(siteDir, renderedMap);
  return { rendered, skipped };
}

if (isMainModule(import.meta.url)) {
  const argv = process.argv.slice(2);
  const opt = (name, fallback) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : fallback; };
  try {
    const siteDir = resolve(opt('--site', join(ROOT, '_site')));
    const outSubdir = opt('--dir', 'shots/parts');
    const blender = opt('--blender', process.env.BLENDER ?? 'blender');
    const width = Number(opt('--width', '800'));
    const height = Number(opt('--height', '600'));
    const samples = Number(opt('--samples', '32'));
    const force = argv.includes('--force');
    const onlyId = opt('--id', null);
    const ids = onlyId ? [onlyId] : pieceIds(ROOT);
    const { rendered, skipped } = buildThumbs({
      root: ROOT,
      siteDir,
      outSubdir,
      ids,
      blender,
      width,
      height,
      samples,
      force,
      log: (line) => console.log(line),
    });
    console.log(`THUMBS OK: rendered ${rendered.length}, kept ${skipped.length} existing raster thumbnail(s)`);
  } catch (error) {
    console.error(`THUMBS FAILED: ${error.message}`);
    process.exitCode = 1;
  }
}
