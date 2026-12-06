import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { activityState, claimUrl, PROJECT_SLUG, slotLabel } from '../src/activity.js';
import { makeReplay, replayFrame } from '../src/replay.js';
import { plotCenter } from '../src/city-grid.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const FORBIDDEN_AI_RE = /\b(?:openai|anthropic|claude|chatgpt|gpt-4|gpt-5|gemini|llama|sonnet|opus|haiku|deepseek|mistral|qwen|codex)\b/i;
const FORBIDDEN_TOKEN_RE = /\btokens?\b/i;
const FORBIDDEN_MONEY_RE = /\b(?:bounty|bounties|prize|prizes|payout|cash|usd|\$\d)\b/i;

describe('Forty tickets contract (desk/items/p001..p040)', () => {
  const itemsDir = join(ROOT, 'desk/items');
  const files = readdirSync(itemsDir).filter((f) => /^p\d{3}\.json$/.test(f)).sort();

  it('contains 40 tickets with Rung 1 bundle slot_kind, detail contract, and concrete credit wording', () => {
    assert.equal(files.length, 40);
    for (const file of files) {
      const item = JSON.parse(readFileSync(join(itemsDir, file), 'utf8'));
      assert.equal(item.slot_kind, 'bundle');
      assert.equal(item.slot_path, `parts/${item.item_id}`);
      assert.equal(item.check_kind, 'auto');
      assert.ok(typeof item.detail.summary === 'string' && item.detail.summary.length >= 60);
      assert.ok(['light', 'standard', 'heavy'].includes(item.detail.effort.model));
      assert.ok(item.detail.needs.some((n) => /Blender 4 or newer/i.test(n)));
      assert.match(item.brief, /handle appears on this tower's brass plaque in the city and in the city's credits list/i);
      assert.ok(plotCenter(item.item_id) !== null);
    }
  });
});

describe('Wording hard rules across site, docs, migration guide, and tickets', () => {
  const checkedPaths = [
    'index.html',
    'README.md',
    'CONTRIBUTING.md',
    'MIGRATION.md',
    'SECURITY.md',
    'docs/FORMAT.md',
    'docs/QUALITY.md',
    'desk/words.json',
    ...readdirSync(join(ROOT, 'desk/items')).filter((f) => f.endsWith('.json')).map((f) => `desk/items/${f}`),
  ];

  it('contains no AI vendor/model names, no word token, no money/prize wording, and no exclamation marks', () => {
    for (const rel of checkedPaths) {
      const text = readFileSync(join(ROOT, rel), 'utf8');
      assert.equal(FORBIDDEN_AI_RE.test(text), false, `${rel} mentions forbidden AI vendor/model name`);
      assert.equal(FORBIDDEN_TOKEN_RE.test(text), false, `${rel} contains forbidden word 'token'`);
      assert.equal(FORBIDDEN_MONEY_RE.test(text), false, `${rel} implies money or prizes`);
      const stripped = rel === 'index.html' ? text.replace(/^<!doctype html>/i, '') : text;
      assert.equal(stripped.includes('!'), false, `${rel} contains an exclamation mark`);
    }
  });
});

describe('Static site, live view, replay, and rendered media', () => {
  it('uses the shared Loopfunder viewer, zero innerHTML, and working live/replay modules', () => {
    const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
    assert.match(html, /desk-kit\.css/);
    assert.doesNotMatch(html, /https?:\/\/[^"']*(?:cdn|unpkg|jsdelivr|googleapis|cdnjs)/i);
    assert.equal(existsSync(join(ROOT, 'src/shared-viewer.js')), true);
    assert.match(
      readFileSync(join(ROOT, 'src/shared-viewer.js'), 'utf8'),
      /https:\/\/loopfunder\.com\/js\/hb-viewer\/v1\/hb-viewer\.js/,
    );
    for (const file of readdirSync(join(ROOT, 'src')).filter((f) => f.endsWith('.js'))) {
      const code = readFileSync(join(ROOT, 'src', file), 'utf8');
      assert.equal(/\.innerHTML\b/.test(code), false, `src/${file} must not use innerHTML`);
    }
    assert.equal(PROJECT_SLUG, 'towers-blender');
    assert.equal(claimUrl('p004'), 'https://loopfunder.com/help-build/towers-blender?claim=p004');
    const st = activityState(null, {
      cursor: 'c1',
      live: [{ item_id: 'p004', state: 'claimed', handle: '~ada', since: '2026-12-02T11:00:00Z' }],
      events: [{ seq: 1, item_id: 'p001', kind: 'accepted', handle: '~towers-seed', at: '2026-12-02T11:00:00Z' }],
    });
    assert.equal(slotLabel(st.live.get('p004')), 'Claimed by ~ada');

    const index = JSON.parse(readFileSync(join(ROOT, 'parts/index.json'), 'utf8'));
    assert.equal(index.counts.total, 40);
    assert.equal(index.counts.built + index.counts.open, 40);
    const rep = makeReplay(index.items);
    assert.equal(rep.events.length, index.counts.built);
    assert.equal(replayFrame(rep, Math.min(3, rep.events.length)).ids.size, Math.min(3, rep.events.length));
  });

  it('has rendered Cycles hero stills for world and mobile', () => {
    for (const rel of [
      'shots/world.jpg',
      'shots/world-mobile.jpg',
    ]) {
      assert.equal(existsSync(join(ROOT, rel)), true, `missing ${rel}`);
      assert.ok(statSync(join(ROOT, rel)).size > 10_000, `${rel} is unexpectedly small`);
    }
  });
});
