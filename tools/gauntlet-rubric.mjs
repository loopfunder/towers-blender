#!/usr/bin/env node
// Deterministic 100-point Rung 2/3 PBR & geometry quality rubric scorer.
// Strictly reads a glTF JSON bundle as untrusted data (no code execution).
import { readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

const MAX_BYTES = 16 * 1024 * 1024;

export function scoreGltf(gltfPath) {
  const st = statSync(gltfPath);
  if (!st.isFile() || st.size > MAX_BYTES) throw new Error("glTF file missing or oversized");
  const doc = JSON.parse(readFileSync(gltfPath, "utf8"));
  const meshes = Array.isArray(doc.meshes) ? doc.meshes : [];
  const materials = Array.isArray(doc.materials) ? doc.materials : [];
  const textures = Array.isArray(doc.textures) ? doc.textures : [];
  const images = Array.isArray(doc.images) ? doc.images : [];
  const accessors = Array.isArray(doc.accessors) ? doc.accessors : [];

  let triangles = 0;
  let hasNormals = false;
  let hasUVs = false;
  for (const m of meshes) {
    for (const p of m.primitives || []) {
      const attrs = p.attributes || {};
      if (attrs.NORMAL != null) hasNormals = true;
      if (attrs.TEXCOORD_0 != null) hasUVs = true;
      if (p.indices != null && accessors[p.indices]) {
        triangles += Math.floor((accessors[p.indices].count || 0) / 3);
      } else if (attrs.POSITION != null && accessors[attrs.POSITION]) {
        triangles += Math.floor((accessors[attrs.POSITION].count || 0) / 3);
      }
    }
  }

  let texturedMats = 0;
  let normalMappedMats = 0;
  let metallicRoughnessMats = 0;
  let clearcoatMats = 0;
  let flatSingleColorMats = 0;
  for (const mat of materials) {
    const pbr = mat.pbrMetallicRoughness || {};
    const hasBaseTex = !!pbr.baseColorTexture;
    const hasMRTex = !!pbr.metallicRoughnessTexture;
    const hasNorm = !!mat.normalTexture;
    const hasCC = !!(mat.extensions && mat.extensions.KHR_materials_clearcoat);
    if (hasBaseTex || hasMRTex) texturedMats++;
    if (hasNorm) normalMappedMats++;
    if (hasMRTex || (typeof pbr.metallicFactor === "number" && pbr.metallicFactor > 0.2)) metallicRoughnessMats++;
    if (hasCC) clearcoatMats++;
    if (!hasBaseTex && !hasMRTex && !hasNorm) flatSingleColorMats++;
  }

  // Score breakdown (100 points total):
  // 1. Geometry craft (25 pts): mesh count, smooth normals, UV unwrap, healthy triangle density
  const geoPts = Math.min(25,
    (triangles >= 8000 ? 12 : triangles >= 3000 ? 8 : triangles >= 1000 ? 4 : 1) +
    (meshes.length >= 6 ? 5 : meshes.length >= 3 ? 3 : 1) +
    (hasNormals ? 4 : 0) +
    (hasUVs ? 4 : 0)
  );

  // 2. PBR texture richness (35 pts): baked albedo, roughness/metallic maps, normal maps
  const texPts = Math.min(35,
    (images.length >= 4 ? 14 : images.length >= 2 ? 9 : images.length >= 1 ? 5 : 0) +
    (texturedMats >= 3 ? 11 : texturedMats >= 1 ? 6 : 0) +
    (normalMappedMats >= 2 ? 10 : normalMappedMats >= 1 ? 6 : 0)
  );

  // 3. Material variety & physical realism (25 pts): multi-material palette, specular/metal/clearcoat variety
  const matPts = Math.min(25,
    (materials.length >= 5 ? 10 : materials.length >= 3 ? 6 : materials.length >= 2 ? 3 : 1) +
    (metallicRoughnessMats >= 2 ? 8 : metallicRoughnessMats >= 1 ? 4 : 0) +
    (clearcoatMats >= 1 ? 4 : 0) +
    (flatSingleColorMats < materials.length ? 3 : 0)
  );

  // 4. Rung 2/3 readiness (15 pts): avoids pastel/primitive look
  const rungPts = Math.min(15,
    (images.length > 0 && hasUVs ? 8 : 0) +
    (triangles >= 6000 && materials.length >= 4 ? 7 : triangles >= 2500 ? 3 : 0)
  );

  const total = geoPts + texPts + matPts + rungPts;
  const tier = total >= 85 ? "Rung 3 Showcase" : total >= 65 ? "Rung 2 PBR" : total >= 40 ? "Rung 1 Procedural" : "Needs Polish";
  const advice = [];
  if (images.length === 0) advice.push("Add baked PBR image textures (albedo, roughness, normal) instead of flat single-color materials.");
  if (normalMappedMats === 0) advice.push("Add normal/bump maps to key materials for crisp surface grain under Cycles lighting.");
  if (!hasUVs) advice.push("UV-unwrap meshes so baked PBR maps project cleanly without stretching.");
  if (triangles < 5000) advice.push("Increase silhouette detail with bevels, fasteners, trim, and smooth curves (target 8k+ tris).");
  if (materials.length < 4) advice.push("Break the asset into distinct materials (e.g. metal, wood, glass, fabric, stone).");

  return {
    project: "towers-blender",
    preset: "golden_hour",
    score: total,
    tier,
    breakdown: { geometry: geoPts, textures: texPts, materials: matPts, readiness: rungPts },
    metrics: {
      triangles,
      meshes: meshes.length,
      materials: materials.length,
      textures: textures.length,
      images: images.length,
      texturedMaterials: texturedMats,
      normalMappedMaterials: normalMappedMats,
      clearcoatMaterials: clearcoatMats,
      hasUVs,
      hasNormals,
      bytes: st.size,
    },
    advice,
  };
}

if (import.meta.url === "file://" + process.argv[1]) {
  const target = process.argv[2];
  if (!target) {
    console.error("Usage: node tools/gauntlet-rubric.mjs <slot-dir-or-gltf-file> [--markdown]");
    process.exit(2);
  }
  const resolved = resolve(target);
  const gltfPath = statSync(resolved).isDirectory() ? join(resolved, "part.gltf") : resolved;
  const r = scoreGltf(gltfPath);
  if (process.argv.includes("--markdown")) {
    console.log(`### Gauntlet Visual & PBR Rubric (${r.project})\n`);
    console.log(`**Score:** ${r.score} / 100 — **${r.tier}**  `);
    console.log(`**Lookdev preset:** \`${r.preset}\`\n`);
    console.log(`| Dimension | Score | Details |`);
    console.log(`| --- | --- | --- |`);
    console.log(`| Geometry craft | ${r.breakdown.geometry} / 25 | ${r.metrics.triangles.toLocaleString()} tris, ${r.metrics.meshes} meshes, UVs: ${r.metrics.hasUVs ? "yes" : "no"} |`);
    console.log(`| PBR textures | ${r.breakdown.textures} / 35 | ${r.metrics.images} baked images, ${r.metrics.texturedMaterials} textured mats, ${r.metrics.normalMappedMaterials} normal-mapped |`);
    console.log(`| Material variety | ${r.breakdown.materials} / 25 | ${r.metrics.materials} materials, ${r.metrics.clearcoatMaterials} clearcoat |`);
    console.log(`| Rung 2/3 readiness | ${r.breakdown.readiness} / 15 | ${(r.metrics.bytes / 1024).toFixed(1)} KB embedded glTF |`);
    if (r.advice.length) {
      console.log("\n**Pass 2 visual-critique checklist:**");
      for (const a of r.advice) console.log(`- ${a}`);
    } else {
      console.log("\nAll deterministic PBR and geometry rubric checks are green. Visually inspect the 4-view Cycles contact sheet before submitting.");
    }
  } else {
    console.log(JSON.stringify(r, null, 2));
  }
}
