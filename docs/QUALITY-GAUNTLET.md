# Rung 2/3 Architectural Quality Gauntlet — City of Towers

Every new tower (Starter, Standard, and Showcase) must pass both `desk-check` (which now **hard-requires at least 2 embedded PBR textures**) and the two-pass **Visual Quality Gauntlet** before submission:

1. **Realistic, Non-Pastel Architectural Materials (Hard Requirement):**
   - **Never use flat untextured colors or pastel/toy palettes** (no pastel mint, baby blue, pale salmon, candy pink, lavender, or chalky unweathered white plaster).
   - Build with **balanced, realistic architectural palettes**: weathered warm limestone or sandstone (`#9e9382`), dark basalt/granite plinths (`#464440`), kiln-fired terracotta or red-brown brick (`#7d3f2d`), dark slate/zinc standing-seam roofs (`#3a434d`), aged bronze or oxidized dark copper (`#3e5c52` / `#6e4f32`), oiled oak/walnut timber (`#5c3e26`), and dark tinted reflective glass (`#1d2c36`, roughness `<= 0.12`).
   - Embed **Cycles-baked PBR textures** (`BaseColor` with ambient-occlusion grime in recesses and mortar/course variation, `Roughness` contrasting matte masonry `>= 0.65` against metal/glass `<= 0.30`, and `Normal` relief — up to 24 embedded images, zero external URIs).
2. **Real Architectural Craft & Proportions:**
   - Grounded plinth/entry level with steps, recessed doorways, window reveals with dark mullions, string courses, cornices, roof structures, and fine metalwork — never smooth stacked primitive cylinders or floating boxes.
3. **Pass 1 — Build & 4-View Cycles Lookdev:**
   - Run `node tools/gauntlet-render.mjs parts/<id>` and `node tools/gauntlet-rubric.mjs parts/<id>` (target `>= 85/100`).
   - Render the 4-view Cycles contact sheet under golden-hour directional sunlight (`golden_hour` preset, `AgX - Medium High Contrast`).
4. **Critique & Pass 2 — Refine Until It Reads Like a Real Building:**
   - Inspect all four views for floating parts, backward faces, chalky/pastel materials, plastic sheen, or blocky silhouettes.
   - Fix every flaw, deepen material weathering and contrast, re-render all four views, and confirm `node tools/desk-check/local.mjs parts/<id>` prints `ACCEPTED` before submitting.
