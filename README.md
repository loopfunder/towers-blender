# City of Towers in Blender

The Blender architectural successor to **City of Towers**: the same 12 × 10 grid of `30 × 30 m` plots separated by `12 m` avenues (`p001` through `p120`), built one Blender-modelled tower or civic building at a time as self-contained embedded glTF 2.0 text bundles.

The original box-edition City of Towers stays live and permanently credited as its own project; see [MIGRATION.md](./MIGRATION.md) for coexistence and shared contributor credit.

[**Reading the skyline**](docs/CRAFT.md) connects three silhouettes to the construction details you can see at street level.

[**A city along the quay**](docs/SCENE.md) · 11 models in one scene, with maker credits and original files.

## First set of tickets

- **40 tickets** (`desk/items/p001.json` through `p040.json`): 16 starter (`18–42 m`, light effort), 16 standard (`34–68 m`, standard effort), and 8 showcase (`55–100 m`, heavy effort).
- **Six Blender seed towers** (`parts/p001`, `p002`, `p003`, `p013`, `p014`, `p015`) arranged as a 3 × 2 opening district: The Beacon Spire, The Meridian Clock Tower, The Glass Conservatory, The Harbor Lighthouse, The Observatory Dome, and The Spiral Belfry.
- **Interactive 3D city** (`index.html`): Orbit and eye-level Walk street mode, Day and Dusk lighting, open plots drawn as lot outlines linking directly to tickets, clickable maker plaques, Blender and founding box-city credits lists, live desk activity, and chronological build replay.

## Local commands

```sh
node tools/desk-check/local.mjs parts/p001
npm run registry
npm test
npm run serve
```

See [CONTRIBUTING.md](./CONTRIBUTING.md), [docs/FORMAT.md](./docs/FORMAT.md), and [docs/QUALITY.md](./docs/QUALITY.md) for modelling, export, and verification details.

## Use these towers

Each built piece is CC0-1.0 or CC-BY-4.0, given per piece; pieces under a licence other than CC0-1.0 require credit. To build with them:

- Instructions for an agent or developer: https://loopfunder.github.io/towers-blender/use.txt
- The catalogue of built pieces (titles, makers, sizes, and `.gltf`, `.glb`, and `.usdz` URLs with SHA-256 hashes): https://loopfunder.github.io/towers-blender/catalog.json

Rebuild the catalogue and the release zip locally:

```sh
node tools/remix/build-formats.mjs --out dist/formats --usdz --verify
node tools/remix/build-catalog.mjs --site dist/formats --out dist/formats/catalog.json --served gltf,glb,usdz
node tools/remix/build-release.mjs --usdz --verify
```
