#!/usr/bin/env node
// One-command Gauntlet Loop runner for towers-blender:
// 1. Runs deterministic local desk-check (geometry/bounds/schema)
// 2. Scores PBR & mesh craft with tools/gauntlet-rubric.mjs
// 3. Renders a 2x2 4-view Cycles contact sheet + hero via local Blender (or --cloud Modal worker)
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { basename, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { scoreGltf } from "./gauntlet-rubric.mjs";

const ROOT = resolve(fileURLToPath(new URL("..", import.meta.url)));
const args = process.argv.slice(2);
const targetArg = args.find((a) => !a.startsWith("-"));
const useCloud = args.includes("--cloud");
const skipLocalCheck = args.includes("--skip-check");

if (!targetArg) {
  console.error("Usage: node tools/gauntlet-render.mjs <slot-dir> [--cloud] [--skip-check]");
  console.error("Example: node tools/gauntlet-render.mjs parts/o0017");
  process.exit(2);
}

const slotDir = resolve(targetArg);
const gltfPath = statSync(slotDir).isDirectory() ? join(slotDir, "part.gltf") : slotDir;
if (!existsSync(gltfPath)) {
  console.error("Missing glTF file:", gltfPath);
  process.exit(1);
}

// 1. Deterministic local geometry & bounds check
if (!skipLocalCheck && existsSync(join(ROOT, "tools/desk-check/local.mjs"))) {
  console.log("[1/3] Running deterministic desk-check...");
  execFileSync(process.execPath, [join(ROOT, "tools/desk-check/local.mjs"), slotDir], {
    cwd: ROOT,
    stdio: "inherit",
  });
}

// 2. Deterministic 100-point PBR & mesh rubric
console.log("[2/3] Scoring PBR & geometry rubric...");
const rubric = scoreGltf(gltfPath);
console.log(`RUBRIC: ${rubric.score}/100 (${rubric.tier}) — ${rubric.metrics.triangles} tris, ${rubric.metrics.materials} mats, ${rubric.metrics.images} baked textures`);
for (const tip of rubric.advice) console.log("  - " + tip);

// 3. Render 4-view Cycles contact sheet (local Blender or --cloud Modal L4 GPU)
const outDir = join(ROOT, ".gauntlet-out", basename(statSync(slotDir).isDirectory() ? slotDir : resolve(slotDir, "..")));
mkdirSync(outDir, { recursive: true });

function findBlender() {
  const candidates = [
    process.env.BLENDER_BIN,
    "/opt/homebrew/bin/blender",
    "/Applications/Blender.app/Contents/MacOS/Blender",
    "/usr/local/bin/blender",
    "/usr/bin/blender",
    "blender",
  ].filter(Boolean);
  for (const bin of candidates) {
    try {
      execFileSync(bin, ["--version"], { stdio: "ignore", timeout: 5000 });
      return bin;
    } catch {}
  }
  return null;
}

if (useCloud && process.env.LOOPFUNDER_RENDER_URL) {
  console.log("[3/3] Calling cloud Cycles lookdev worker (golden_hour, contact_sheet=true)...");
  const gltfB64 = readFileSync(gltfPath).toString("base64");
  const resp = await fetch(process.env.LOOPFUNDER_RENDER_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(process.env.LOOPFUNDER_RENDER_KEY ? { Authorization: "Bearer " + process.env.LOOPFUNDER_RENDER_KEY } : {}),
    },
    body: JSON.stringify({ gltf_b64: gltfB64, preset: "golden_hour", contact_sheet: true }),
  });
  if (!resp.ok) throw new Error("Cloud render failed: " + resp.status);
  const data = await resp.json();
  if (data.contact_sheet_b64) writeFileSync(join(outDir, "gauntlet-contact.jpg"), Buffer.from(data.contact_sheet_b64, "base64"));
  if (data.hero_b64) writeFileSync(join(outDir, "gauntlet-hero.jpg"), Buffer.from(data.hero_b64, "base64"));
  console.log("Saved cloud renders to:", outDir);
} else {
  const blender = findBlender();
  if (!blender) {
    console.log("[3/3] Local Blender not found. Install Blender 4+ or set LOOPFUNDER_RENDER_URL and pass --cloud.");
    process.exit(0);
  }
  console.log(`[3/3] Rendering 4-view Cycles contact sheet with ${blender} (preset: golden_hour)...`);
  const out = execFileSync(
    blender,
    ["--background", "--python", join(ROOT, "tools/gauntlet_blender.py"), "--", gltfPath, outDir, "golden_hour"],
    { cwd: ROOT, encoding: "utf8", maxBuffer: 16 * 1024 * 1024 },
  );
  const line = out.split("\n").find((l) => l.startsWith("GAUNTLET_RENDER_JSON:"));
  if (line) {
    const t = JSON.parse(line.slice("GAUNTLET_RENDER_JSON:".length));
    console.log("CONTACT SHEET:", t.contact_sheet);
    console.log("BEAUTY HERO:  ", t.hero);
    console.log(`TONAL RANGE:  p05=${t.luma_p05} p50=${t.luma_p50} p95=${t.luma_p95} (dynamic_range=${t.dynamic_range}, clipped_white=${t.clipped_white_pct}%)`);
    for (const w of t.warnings) console.log("  WARN:", w);
    console.log("\nNEXT STEP: Open the 4-view contact sheet image, inspect every angle for floating parts, backward faces, or flat shading, fix them in Pass 2, and re-run.");
  }
}
