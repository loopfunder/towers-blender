// Build the release bundle: dist/<slug>-<commit12>.zip
//
//   node tools/remix/build-release.mjs            gltf + glb for every built piece
//   node tools/remix/build-release.mjs --usdz     also USDZ (needs Blender 4.2+ on PATH or --blender)
//
// The zip holds one folder with catalog.json, use.txt, the licence files, CREDITS.txt and
// <catalog>/<id>/{part.gltf, part.json, part.glb[, part.usdz]}. Entries are sorted and carry a fixed
// date, so the same commit gives the same zip (USDZ bytes depend on the Blender build).
// Maker credit comes from desk/credits.json (the Desk credit ledger), never git author history.
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { crc32, deflateRawSync, inflateRawSync } from 'node:zlib';
import { buildCatalog, catalogText, CREDIT_LINE, indexFromDisk, normalizeIndex } from './build-catalog.mjs';
import { buildFormats, verifyFormats } from './build-formats.mjs';
import {
  assertCleanMaker, assertCreditMatchesMaker, CATALOG_DIR, COMPANION_FILES, gitCommit, GLTF_FILE, isMainModule,
  LICENCE, META_FILE, PROJECT_SLUG, PROJECT_TITLE,
} from './lib.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const DOS_DATE_1980_01_01 = (0 << 9) | (1 << 5) | 1;

export function creditsText(catalog) {
  const lines = [
    `${PROJECT_TITLE}: credits`,
    `Built from commit ${catalog.commit}`,
    '',
    ...LICENCE.credits_intro,
    '',
    `  ${CREDIT_LINE}`,
    '',
    'Pieces and their makers (verified against the Desk credit ledger):',
    '',
  ];
  for (const p of catalog.pieces) {
    assertCleanMaker(p.maker, { verifiedDeskMaker: true, context: p.id });
    assertCreditMatchesMaker({ maker: p.maker, credit: p.credit, context: p.id });
    lines.push(`  ${p.id}  ${p.title}  by ${p.maker}  (${p.licence})`);
  }
  lines.push('', `The code in the repository is ${LICENCE.code} (see LICENSE).`, `Repository: ${catalog.links.repo}`, '');
  return lines.join('\n');
}

function walk(dir, prefix = '') {
  const out = [];
  for (const name of readdirSync(dir).sort()) {
    const abs = join(dir, name);
    const rel = prefix ? `${prefix}/${name}` : name;
    if (statSync(abs).isDirectory()) out.push(...walk(abs, rel));
    else out.push(rel);
  }
  return out;
}

export function writeZip(files) {
  const locals = [];
  const centrals = [];
  let offset = 0;
  for (const { name, data } of files) {
    const nameBuf = Buffer.from(name, 'utf8');
    const packed = deflateRawSync(data, { level: 9 });
    const crc = crc32(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(8, 8);
    local.writeUInt16LE(0, 10);
    local.writeUInt16LE(DOS_DATE_1980_01_01, 12);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(packed.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(nameBuf.length, 26);
    local.writeUInt16LE(0, 28);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE((3 << 8) | 20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x0800, 8);
    central.writeUInt16LE(8, 10);
    central.writeUInt16LE(0, 12);
    central.writeUInt16LE(DOS_DATE_1980_01_01, 14);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(packed.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(nameBuf.length, 28);
    central.writeUInt32LE((0o100644 << 16) >>> 0, 38);
    central.writeUInt32LE(offset, 42);
    locals.push(local, nameBuf, packed);
    centrals.push(central, nameBuf);
    offset += local.length + nameBuf.length + packed.length;
  }
  const cd = Buffer.concat(centrals);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(files.length, 8);
  end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(cd.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, cd, end]);
}

export function readZipEntries(buf) {
  const eocd = buf.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]));
  if (eocd < 0) throw new Error('no end of central directory');
  const count = buf.readUInt16LE(eocd + 10);
  let p = buf.readUInt32LE(eocd + 16);
  const entries = [];
  for (let i = 0; i < count; i++) {
    if (buf.readUInt32LE(p) !== 0x02014b50) throw new Error('bad central directory entry');
    const method = buf.readUInt16LE(p + 10);
    const crc = buf.readUInt32LE(p + 16);
    const csize = buf.readUInt32LE(p + 20);
    const nameLen = buf.readUInt16LE(p + 28);
    const extraLen = buf.readUInt16LE(p + 30);
    const commentLen = buf.readUInt16LE(p + 32);
    const localAt = buf.readUInt32LE(p + 42);
    const name = buf.subarray(p + 46, p + 46 + nameLen).toString('utf8');
    const dataAt = localAt + 30 + buf.readUInt16LE(localAt + 26) + buf.readUInt16LE(localAt + 28);
    const raw = buf.subarray(dataAt, dataAt + csize);
    const data = method === 8 ? inflateRawSync(raw) : Buffer.from(raw);
    if (crc32(data) !== crc) throw new Error(`crc mismatch in ${name}`);
    entries.push({ name, data });
    p += 46 + nameLen + extraLen + commentLen;
  }
  return entries;
}

export function buildRelease({
  root = ROOT,
  index: rawIndex,
  outDir,
  commit,
  usdz = false,
  blender = 'blender',
  verify = false,
  creditsPath = null,
  log = () => {},
}) {
  const index = normalizeIndex(rawIndex);
  const name = `${PROJECT_SLUG}-${commit.slice(0, 12)}`;
  const stage = join(outDir, name);
  rmSync(stage, { recursive: true, force: true });
  mkdirSync(stage, { recursive: true });
  const ids = index.items.filter((i) => i.built).map((i) => i.id).sort();
  for (const id of ids) {
    mkdirSync(join(stage, CATALOG_DIR, id), { recursive: true });
    for (const f of [GLTF_FILE, META_FILE]) copyFileSync(join(root, CATALOG_DIR, id, f), join(stage, CATALOG_DIR, id, f));
    for (const cf of COMPANION_FILES) {
      const src = join(root, CATALOG_DIR, id, cf);
      if (existsSync(src)) copyFileSync(src, join(stage, CATALOG_DIR, id, cf));
    }
  }
  const results = buildFormats({ root, outDir: stage, ids, usdz, blender, log });
  if (verify) {
    const { problems } = verifyFormats({ root, results, blender });
    if (problems.length) throw new Error(`verification failed:\n${problems.join('\n')}`);
    log(`verified ${results.length} pieces in Blender`);
  }
  // Hash the files exactly as staged: this catalogue describes this zip and nothing else.
  const catalog = buildCatalog({
    root,
    index,
    siteDir: stage,
    commit,
    served: ['gltf', 'glb'],
    releaseRoot: `${name}/`,
    creditsPath,
  });
  writeFileSync(join(stage, 'catalog.json'), catalogText(catalog));
  writeFileSync(join(stage, 'CREDITS.txt'), creditsText(catalog));
  copyFileSync(join(root, 'use.txt'), join(stage, 'use.txt'));
  for (const f of LICENCE.files) {
    if (existsSync(join(root, f))) copyFileSync(join(root, f), join(stage, f));
  }
  const zip = writeZip(walk(stage).map((rel) => ({ name: `${name}/${rel}`, data: readFileSync(join(stage, rel)) })));
  const zipPath = join(outDir, `${name}.zip`);
  writeFileSync(zipPath, zip);
  return { zipPath, stage, catalog };
}

// The registry builds the index; a project without one yet is listed from disk.
async function releaseIndex(root, { creditsPath = null } = {}) {
  const registry = join(root, 'tools/registry/registry-format.mjs');
  if (!existsSync(registry)) return indexFromDisk(root, { creditsPath });
  const { buildIndexData } = await import(pathToFileURL(registry).href);
  return buildIndexData(root, { local: false });
}

if (isMainModule(import.meta.url)) {
  const argv = process.argv.slice(2);
  const opt = (flag, fallback) => { const i = argv.indexOf(flag); return i >= 0 ? argv[i + 1] : fallback; };
  try {
    const creditsPath = opt('--credits', null);
    const { zipPath, catalog } = buildRelease({
      index: await releaseIndex(ROOT, { creditsPath }),
      outDir: resolve(opt('--out', join(ROOT, 'dist'))),
      commit: opt('--commit') ?? gitCommit(ROOT),
      usdz: argv.includes('--usdz'),
      verify: argv.includes('--verify'),
      blender: opt('--blender', process.env.BLENDER ?? 'blender'),
      creditsPath,
      log: (line) => console.log(line),
    });
    console.log(`RELEASE OK: ${zipPath} (${statSync(zipPath).size} bytes, ${catalog.pieces.length} pieces)`);
  } catch (error) {
    console.error(`RELEASE FAILED: ${error.message}`);
    process.exitCode = 1;
  }
}
