import test from 'node:test';
import assert from 'node:assert/strict';
import { cpSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildIndexData } from '../tools/registry/registry-format.mjs';

const source = fileURLToPath(new URL('../', import.meta.url));

test('a published model photo follows its verified bundle and stays off vacant lots', (t) => {
  const root = mkdtempSync(join(source, '.photo-test-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  cpSync(join(source, 'desk'), join(root, 'desk'), { recursive: true });
  mkdirSync(join(root, 'parts'));
  const id = 'p012';
  cpSync(join(source, 'test/fixtures/p001'), join(root, 'parts', id), { recursive: true });
  mkdirSync(join(root, 'shots/parts'), { recursive: true });
  const rows = () => buildIndexData(root, { local: true }).items;
  const built = () => rows().find(row => row.item_id === id);
  const preview = row => row.preview;
  const generated = 'thumbs/slot-p012.svg';
  const digest = built().part.bundle_sha256;
  const legacy = 'shots/parts/' + id + '.jpg';
  const photo = 'shots/parts/' + id + '-' + digest + '.jpg';
  writeFileSync(join(root, 'shots/parts/' + id + '-' + '0'.repeat(64) + '.jpg'), '');
  assert.equal(preview(built()), generated);
  writeFileSync(join(root, legacy), '');
  assert.equal(preview(built()), legacy);
  writeFileSync(join(root, photo), '');
  assert.equal(preview(built()), photo);
  const vacant = rows().find(row => !row.built);
  writeFileSync(join(root, 'shots/parts/' + vacant.item_id + '-' + digest + '.jpg'), '');
  assert.equal(preview(rows().find(row => row.item_id === vacant.item_id)), 'thumbs/slot-' + vacant.item_id + '.svg');
});
