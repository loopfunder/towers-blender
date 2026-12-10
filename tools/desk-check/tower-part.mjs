// Pure-Node deterministic verifier for City of Towers in Blender (Rung 1 embedded glTF 2.0 bundles).
// Reuses the hardened orchard-parts geometry engine (1 mm weld deduplication, triangle-island connectivity,
// strict JSON, single-scene graph, structural URI check) adapted for 30 x 30 m city plots and tier height bands.
import { existsSync, lstatSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { countFloatingIslands, geometryDistance, inspectGltfGeometry, MAX_GLTF_BYTES } from './lib/glb-geometry.mjs';
import { parseStrictJson } from './lib/strict-json.mjs';

export const STAGE = 'tower-part';
export const MAX_BUNDLE_FILES = 3;
export const MAX_BUNDLE_BYTES = 8 * 1024 * 1024; // 8 MiB
export const MAX_BUILD_PY_BYTES = 65536; // 64 KiB
export const ALLOWED_BUNDLE_FILES = new Set(['build.py', 'part.gltf', 'part.json']);
export const ALLOWED_LICENCES = new Set(['CC0-1.0', 'CC-BY-4.0']);

export const TIER_TRIANGLE_RANGES = {
  starter: { min: 2000, max: 12000 },
  standard: { min: 8000, max: 30000 },
  showcase: { min: 20000, max: 65000 },
};

export const TIER_HEIGHT_BANDS = {
  starter: { min: 18, max: 42 },
  standard: { min: 34, max: 68 },
  showcase: { min: 55, max: 100 },
};

const PART_META_KEYS = new Set(['title', 'note', 'licence', 'tool', 'tool_version']);
const DISALLOWED_TEXT_RE = /[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]/;
const DISALLOWED_SCRIPT_RE = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff\ufffd]/;

function checkCleanTextField(name, value, minLen, maxLen) {
  if (typeof value !== 'string') {
    throw new Error(`part.json ${name} is missing (needs ${minLen} to ${maxLen} characters)`);
  }
  if (DISALLOWED_TEXT_RE.test(value)) {
    throw new Error(`part.json ${name} contains disallowed control, bidi, or zero-width characters`);
  }
  const trimmed = value.trim();
  if (trimmed.length < minLen || trimmed.length > maxLen) {
    throw new Error(`part.json ${name} length ${trimmed.length}, needs ${minLen} to ${maxLen} single-line characters`);
  }
  return trimmed;
}

export function parsePartMetadata(rawText) {
  if (typeof rawText !== 'string' || !rawText.length || Buffer.byteLength(rawText, 'utf8') > 8192) {
    throw new Error('part.json is empty or exceeds 8192 bytes');
  }
  let doc;
  try {
    doc = parseStrictJson(rawText, { maxDepth: 4, unsignedIntegers: false });
  } catch (err) {
    throw new Error(`part.json is not valid JSON (${err.message})`);
  }
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) {
    throw new Error('part.json must be a JSON object');
  }
  for (const key of Object.keys(doc)) {
    if (!PART_META_KEYS.has(key)) {
      throw new Error(`part.json has unknown key '${key}' (allowed: title, note, licence, tool, tool_version)`);
    }
  }
  const title = checkCleanTextField('title', doc.title, 3, 100);
  const note = checkCleanTextField('note', doc.note, 10, 240);
  if (typeof doc.licence !== 'string' || !ALLOWED_LICENCES.has(doc.licence)) {
    throw new Error(`part.json licence '${doc.licence ?? 'missing'}' is not allowed (needed CC0-1.0 or CC-BY-4.0)`);
  }
  const tool = checkCleanTextField('tool', doc.tool, 2, 60);
  const tool_version = checkCleanTextField('tool_version', doc.tool_version, 1, 40);
  return { title, note, licence: doc.licence, tool, tool_version };
}

export function loadExistingPartsContext(partsDir, excludeItemId = null) {
  const fingerprints = [];
  if (!existsSync(partsDir) || !lstatSync(partsDir).isDirectory()) {
    return { fingerprints };
  }
  for (const name of readdirSync(partsDir).sort()) {
    if (name === excludeItemId || name.startsWith('.') || name === 'index.json') continue;
    const slotDir = join(partsDir, name);
    if (!lstatSync(slotDir).isDirectory()) continue;
    const gltfPath = join(slotDir, 'part.gltf');
    if (!existsSync(gltfPath) || !lstatSync(gltfPath).isFile()) continue;
    try {
      const geom = inspectGltfGeometry(readFileSync(gltfPath), { maxTriangles: 120_000, maxVertices: 200_000, fastContext: true });
      if (geom.ok && geom.fingerprint) {
        fingerprints.push({ item_id: name, fingerprint: geom.fingerprint });
      }
    } catch {
      // Skip unreadable sibling entries; registry verification catches corrupted slots independently.
    }
  }
  return { fingerprints };
}

export function verifyPartBundle({
  itemId,
  files,
  spec,
  existingFingerprints = [],
  bundleSha256 = '',
}) {
  const fail = (reason) => ({
    stage: STAGE,
    item_id: itemId,
    bundle_sha256: bundleSha256,
    accepted: false,
    reason,
  });

  if (!Array.isArray(files) || files.length === 0) {
    return fail('found 0 files in bundle, need part.gltf and part.json (and optional build.py, up to 3 files)');
  }
  const maxFiles = Math.min(spec?.limits?.max_files ?? MAX_BUNDLE_FILES, MAX_BUNDLE_FILES);
  if (files.length > maxFiles) {
    return fail(`found ${files.length} files in bundle, maximum allowed is ${maxFiles} (build.py, part.gltf, and part.json)`);
  }

  const maxBytes = spec?.limits?.max_bytes ?? MAX_BUNDLE_BYTES;
  let totalBytes = 0;
  const byRel = new Map();
  for (const f of files) {
    if (!ALLOWED_BUNDLE_FILES.has(f.rel)) {
      return fail(`disallowed bundle file '${f.rel}'; only build.py, part.gltf, and part.json are allowed`);
    }
    if (byRel.has(f.rel)) {
      return fail(`duplicate bundle file '${f.rel}'`);
    }
    const byteLen = Number.isSafeInteger(f.bytes) ? f.bytes : Buffer.byteLength(f.text ?? '', 'utf8');
    totalBytes += byteLen;
    byRel.set(f.rel, f);
  }
  if (totalBytes > maxBytes) {
    return fail(`bundle total size is ${totalBytes} bytes, maximum allowed is ${maxBytes} bytes`);
  }

  const metaFile = byRel.get('part.json');
  const gltfFile = byRel.get('part.gltf');
  const buildPyFile = byRel.get('build.py');
  if (!metaFile) return fail('missing required bundle file part.json');
  if (!gltfFile) return fail('missing required bundle file part.gltf');

  if (buildPyFile) {
    const buildPyBytes = Number.isSafeInteger(buildPyFile.bytes)
      ? buildPyFile.bytes
      : Buffer.byteLength(buildPyFile.text ?? '', 'utf8');
    if (buildPyBytes <= 0 || typeof buildPyFile.text !== 'string' || !buildPyFile.text.trim()) {
      return fail('build.py is empty');
    }
    if (buildPyBytes > MAX_BUILD_PY_BYTES) {
      return fail(`build.py is ${buildPyBytes} bytes, maximum allowed is ${MAX_BUILD_PY_BYTES} bytes`);
    }
    if (DISALLOWED_SCRIPT_RE.test(buildPyFile.text)) {
      return fail('build.py contains disallowed control, bidi, zero-width, or invalid UTF-8 characters');
    }
  }

  let meta;
  try {
    meta = parsePartMetadata(metaFile.text);
  } catch (err) {
    return fail(err.message);
  }

  const limits = spec?.limits ?? {};
  const tier = spec?.tier ?? 'starter';
  const tierTri = TIER_TRIANGLE_RANGES[tier] ?? TIER_TRIANGLE_RANGES.starter;
  const tierHeight = TIER_HEIGHT_BANDS[tier] ?? TIER_HEIGHT_BANDS.starter;
  const minTriangles = limits.min_triangles ?? tierTri.min;
  const maxTriangles = limits.max_triangles ?? tierTri.max;
  const maxVertices = limits.max_vertices ?? Math.max(100_000, maxTriangles * 3);
  const maxDegenerateRatio = limits.max_degenerate_ratio ?? 0.02;
  const maxTextureDim = limits.max_texture_dim ?? 1024;
  const maxTextures = limits.max_textures ?? 24;

  const gltfBytes = Buffer.byteLength(gltfFile.text, 'utf8');
  if (gltfBytes > MAX_GLTF_BYTES) {
    return fail(`part.gltf is ${gltfBytes} bytes, maximum allowed is ${MAX_GLTF_BYTES} bytes`);
  }

  const parseTriCeiling = Math.max(maxTriangles + 10_000, 75_000);
  const geom = inspectGltfGeometry(gltfFile.text, {
    maxTriangles: parseTriCeiling,
    maxVertices,
    maxTextures,
    maxTextureDim,
    maxDegenerateRatio,
    requireMaterial: true,
  });
  if (!geom.ok) {
    return fail(geom.reason);
  }

  if (geom.triangles < minTriangles) {
    return fail(`found ${geom.triangles} unique triangles, this ${tier} plot needs at least ${minTriangles} (allowed range ${minTriangles} to ${maxTriangles})`);
  }
  if (geom.triangles > maxTriangles) {
    return fail(`found ${geom.triangles} unique triangles, this ${tier} plot allows at most ${maxTriangles} (allowed range ${minTriangles} to ${maxTriangles})`);
  }

  // Slot footprint and height containment in plot-local metres
  const env = spec?.envelope;
  const envEps = 0.01;
  if (env) {
    const eb = geom.accessorBounds;
    for (let k = 0; k < 3; k++) {
      const axis = ['X', 'Y', 'Z'][k];
      if (eb.min[k] < env.min[k] - envEps || eb.max[k] > env.max[k] + envEps) {
        return fail(
          `tower exceeds plot slot box on ${axis}: found [${eb.min[k].toFixed(3)}, ${eb.max[k].toFixed(3)}] m, plot allows [${env.min[k]}, ${env.max[k]}] m`,
        );
      }
    }
  }

  // Tier height band check
  const minHeight = spec?.height_band?.min_m ?? tierHeight.min;
  const maxHeight = spec?.height_band?.max_m ?? tierHeight.max;
  const towerHeight = geom.bounds.max[1];
  if (towerHeight < minHeight) {
    return fail(`tower height is ${towerHeight.toFixed(2)} m, this ${tier} plot requires at least ${minHeight} m (band ${minHeight} to ${maxHeight} m)`);
  }
  if (towerHeight > maxHeight + 0.02) {
    return fail(`tower height is ${towerHeight.toFixed(2)} m, this ${tier} plot allows at most ${maxHeight} m (band ${minHeight} to ${maxHeight} m)`);
  }

  // Ground plane seating + welded triangle-island connectivity
  const tol = spec?.tolerance_m ?? 0.02;
  const gp = spec?.ground_plane ?? { axis: 'y', value: 0.0, label: 'plot plinth Y = 0.0 m' };
  const actualMin = geom.bounds.min[1];
  const gap = Math.abs(actualMin - gp.value);
  if (gap > tol) {
    return fail(
      `tower does not rest on ${gp.label}: found min Y = ${actualMin.toFixed(4)} m (gap ${gap.toFixed(4)} m), needed ${gp.value.toFixed(4)} m within ${tol.toFixed(3)} m`,
    );
  }
  const floating = countFloatingIslands(geom.islands, gp, { connectTol: 0.005, partMinOnAxis: actualMin });
  if (floating > 0) {
    return fail(
      `found ${floating} floating/disconnected triangle island(s) not contacting ${gp.label} or a grounded island within 5 mm; all islands must connect`,
    );
  }

  // Craft & richness checks
  // Already-merged early towers (before the Rung 2/3 PBR texture floor) are grandfathered for index rebuilds;
  // every new tower across all tiers (starter, standard, showcase) must embed real baked PBR textures.
  const LEGACY_UNTEXTURED_PLOTS = new Set([
    'p001', 'p002', 'p003', 'p004', 'p005', 'p006', 'p007', 'p008', 'p010', 'p013', 'p014', 'p015', 'p018', 'p026', 'p027',
  ]);
  const minTextures = limits.min_textures ?? (LEGACY_UNTEXTURED_PLOTS.has(itemId) ? 0 : 2);
  if (geom.textures < minTextures) {
    return fail(
      `found ${geom.textures} embedded PBR texture(s), this plot requires at least ${minTextures} baked PBR textures (albedo + roughness/normal maps); flat untextured colors are not accepted`,
    );
  }
  if (limits.min_parts !== undefined && geom.parts < limits.min_parts) {
    return fail(`found ${geom.parts} mesh parts, this plot needs at least ${limits.min_parts}`);
  }
  if (limits.min_materials !== undefined && geom.materials < limits.min_materials) {
    return fail(`found ${geom.materials} materials, this plot needs at least ${limits.min_materials}`);
  }
  if (limits.min_surface_area_m2 !== undefined && geom.surfaceArea < limits.min_surface_area_m2) {
    return fail(`found surface area ${geom.surfaceArea.toFixed(1)} m^2, this plot needs at least ${limits.min_surface_area_m2} m^2`);
  }
  if (Array.isArray(limits.min_extent_m) && limits.min_extent_m.length === 3) {
    for (let k = 0; k < 3; k++) {
      const axis = ['X', 'Y', 'Z'][k];
      if (geom.bounds.extent[k] < limits.min_extent_m[k]) {
        return fail(
          `found extent ${geom.bounds.extent[k].toFixed(2)} m on ${axis}, this plot needs at least ${limits.min_extent_m[k]} m`,
        );
      }
    }
  }

  // "Not blocky" geometry floor
  const minOffAxis = limits.min_off_axis_area_share ?? 0.15;
  const minNormals = limits.min_distinct_normals ?? 18;
  if (geom.offAxisAreaShare < minOffAxis) {
    return fail(
      `tower is too blocky: ${(geom.offAxisAreaShare * 100).toFixed(1)}% of surface area has normals off-axis (> 5 deg from X/Y/Z), this plot needs at least ${(minOffAxis * 100).toFixed(1)}%`,
    );
  }
  if (geom.distinctNormals < minNormals) {
    return fail(
      `tower is too blocky: found ${geom.distinctNormals} distinct face normal directions, this plot needs at least ${minNormals} (axis-aligned boxes have at most 6)`,
    );
  }

  // Distinctness against existing accepted towers
  const minDist = limits.min_distance ?? 0.05;
  for (const prev of existingFingerprints) {
    if (prev.item_id === itemId) continue;
    const dist = geometryDistance(geom.fingerprint, prev.fingerprint);
    if (dist < minDist) {
      return fail(
        `tower geometry is too similar to accepted plot ${prev.item_id} (distance ${dist.toFixed(4)}, needs at least ${minDist})`,
      );
    }
  }

  return {
    stage: STAGE,
    item_id: itemId,
    bundle_sha256: bundleSha256,
    accepted: true,
    summary: `${itemId}: ${geom.triangles} tris, ${towerHeight.toFixed(1)} m, ${geom.materials} mats, ${(geom.offAxisAreaShare * 100).toFixed(1)}% off-axis, ${geom.distinctNormals} normals, ${totalBytes} B`,
    meta,
    stats: {
      triangles: geom.triangles,
      vertices: geom.vertices,
      parts: geom.parts,
      materials: geom.materials,
      textures: geom.textures,
      height_m: Math.round(towerHeight * 100) / 100,
      surface_area_m2: Math.round(geom.surfaceArea * 100) / 100,
      degenerate_triangles: geom.degenerateTriangles,
      degenerate_ratio: geom.degenerateRatio,
      off_axis_area_share: geom.offAxisAreaShare,
      distinct_normals: geom.distinctNormals,
      total_bytes: totalBytes,
      file_count: files.length,
      bounds: geom.bounds,
      fingerprint_hash: geom.fingerprint.hash,
    },
    fingerprint: geom.fingerprint,
  };
}
