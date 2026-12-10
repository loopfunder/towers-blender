# Security Model: City of Towers in Blender

City of Towers in Blender accepts **self-contained UTF-8 glTF 2.0 bundles**: up to 3 files per slot (`parts/<id>/part.gltf`, `parts/<id>/part.json`, and optional `parts/<id>/build.py`), capped at **8 MiB** total.

## Verification boundaries

- **Pure-Node static parsing**: `tools/desk-check/tower-part.mjs` and `tools/desk-check/lib/glb-geometry.mjs` parse JSON and base64 buffer bytes directly. Contributed files are never imported, executed, or passed to Blender in CI or in the desk pipeline.
- **No Blender in production intake**: Blender is used locally by contributors to author models and locally by maintainers to render showcase stills and flyovers. The automated desk check runs inside an isolated `--network=none`, `--read-only` Node 22 container (`Dockerfile.sandbox`).
- **Strict Pages publish allowlist**: `.github/workflows/main.yml` publishes only `parts/index.json` and each slot's `part.gltf` and `part.json`, blocking HTML, SVG, or script payloads from ever reaching GitHub Pages.
- **Zero external URIs**: Only `buffers[i].uri` and `images[i].uri` may carry data URIs; any external URL or `uri` key elsewhere in the glTF document is rejected.
- **Safe DOM rendering**: All contributed titles, notes, and maker handles are written to the page via `textContent` (never `innerHTML`), and the offline browser glTF loader enforces the same single-scene, float32 `POSITION` rules as the checker.
