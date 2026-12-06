// Site wording rule: the word "wave" (as in "wave 1", "opening wave") must not appear on the
// site, in its scripts, generated files, ticket text shown on the site, or image alt text.
// Contributor slot files (parts/<id>/*) are not scanned: they are not the site's to change.
// "waveguide" is a different word (a microwave conduit) and is allowed.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const WAVE_RE = /\bwaves?\b/i;
const TEXT_EXT = /\.(?:html|js|mjs|css|md|txt|json|svg)$/i;

function walk(dir) {
  const out = [];
  if (!existsSync(dir)) return out;
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) out.push(...walk(p));
    else if (TEXT_EXT.test(name)) out.push(p);
  }
  return out;
}

function siteFiles() {
  const files = [];
  for (const f of readdirSync(ROOT)) {
    if (TEXT_EXT.test(f) && f !== 'package-lock.json') files.push(join(ROOT, f));
  }
  for (const d of ['src', 'docs', 'desk', 'thumbs', 'premiere', 'release', 'shots']) files.push(...walk(join(ROOT, d)));
  files.push(join(ROOT, 'parts/index.json'));
  const makeItems = join(ROOT, 'tools/desk-check/make-items.mjs');
  if (existsSync(makeItems)) files.push(makeItems);
  return files.filter((f) => existsSync(f));
}

test('no "wave" wording anywhere on the site, its scripts, generated files or ticket text', () => {
  const hits = [];
  for (const file of siteFiles()) {
    const lines = readFileSync(file, 'utf8').split('\n');
    lines.forEach((line, i) => {
      if (WAVE_RE.test(line)) hits.push(`${relative(ROOT, file)}:${i + 1}: ${line.trim().slice(0, 120)}`);
    });
  }
  assert.deepEqual(hits, [], `found "wave" wording:\n${hits.join('\n')}`);
});
