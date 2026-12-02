// Container entry point executed by sandbox.mjs inside the --network=none Node 22 container.
import { createHash } from 'node:crypto';
import { lstatSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { computeBundleDigest, decodeUtf8, isMainModule, ITEM_ID_RE, readBaseJson, safeText } from './lib/common.mjs';
import { loadExistingPartsContext, STAGE, verifyPartBundle } from './tower-part.mjs';

function loadInputDir(root, prefix = '') {
  const out = [];
  for (const name of readdirSync(root).sort()) {
    const full = join(root, name);
    const st = lstatSync(full);
    if (st.isSymbolicLink()) throw new Error('symlink found in sandbox input');
    const rel = prefix ? `${prefix}/${name}` : name;
    if (st.isDirectory()) {
      out.push(...loadInputDir(full, rel));
    } else if (st.isFile()) {
      const buf = readFileSync(full);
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
  return out;
}

export function main() {
  const inputDir = process.env.DESK_INPUT_DIR || '/work/input';
  const baseDir = process.env.DESK_BASE_DIR || '/work/base';
  const outDir = process.env.DESK_OUT_DIR || '/work/out';
  const itemId = process.env.DESK_ITEM_ID || '';

  if (!ITEM_ID_RE.test(itemId)) {
    throw new Error('missing or invalid DESK_ITEM_ID');
  }
  const files = loadInputDir(inputDir);
  const bundleSha256 = computeBundleDigest(files);
  const item = readBaseJson(join(baseDir, 'desk/items', `${itemId}.json`), { unsignedIntegers: false });
  const { fingerprints } = loadExistingPartsContext(join(baseDir, 'parts'), itemId);

  const res = verifyPartBundle({
    itemId,
    files,
    spec: item.spec,
    existingFingerprints: fingerprints,
    bundleSha256,
  });

  const verdict = {
    stage: STAGE,
    item_id: itemId,
    accepted: res.accepted,
    bundle_sha256: bundleSha256,
    ...(res.summary ? { summary: res.summary } : {}),
    ...(res.reason ? { reason: res.reason } : {}),
    ...(res.stats ? { stats: res.stats } : {}),
  };
  writeFileSync(join(outDir, 'sandbox-verdict.json'), `${JSON.stringify(verdict, null, 2)}\n`);
  return verdict.accepted ? 0 : 1;
}

if (isMainModule(import.meta)) {
  try {
    process.exitCode = main();
  } catch (error) {
    const outDir = process.env.DESK_OUT_DIR || '/work/out';
    const itemId = process.env.DESK_ITEM_ID || 'unknown';
    const verdict = {
      stage: STAGE,
      item_id: itemId,
      bundle_sha256: process.env.DESK_BUNDLE_SHA256 || '',
      accepted: false,
      reason: safeText(error.message, 180),
    };
    try { writeFileSync(join(outDir, 'sandbox-verdict.json'), `${JSON.stringify(verdict, null, 2)}\n`); } catch { /* ignore */ }
    process.exitCode = 1;
  }
}
