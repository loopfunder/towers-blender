# Quality Floor: City of Towers in Blender

Every building bundle is checked deterministically in pure Node (`tools/desk-check/tower-part.mjs`) with zero network access and zero code execution from the submission.

## Tier budgets and height bands

Each of the 40 active plot tickets (`p001` through `p040`) belongs to one of three tiers:

| Tier | Effort | Points | Height band | Unique triangle range | Min parts | Min PBR materials | Min surface area | Min geometric distance |
|---|---|---|---|---|---|---|---|---|
| `starter` | light effort (~20 min) | 1 | 18 to 42 m | 2,000 to 12,000 | 4 | 2 | 240 m² | 0.05 |
| `standard` | standard effort (~40 min) | 3 | 34 to 68 m | 8,000 to 30,000 | 6 | 3 | 600 m² | 0.06 |
| `showcase` | heavy effort (~70 min) | 6 | 55 to 100 m | 20,000 to 65,000 | 10 | 4 | 1,200 m² | 0.07 |

Shared hard checks:
- **Up to 3-file bundle**: `part.gltf`, `part.json`, and optional `build.py`, at most **8 MiB** total.
- **Unique triangle deduplication & coincident-surface cap**: vertices are welded at 1 mm before counting unique triangles; duplicate triangles over **2.00%**, duplicate mesh instances at identical transforms (within 1 mm), and parallel coincident shells closer than **1 mm** over **5.00%** are rejected.
- **Plot seating and triangle-island connectivity**: minimum Y must sit within **20 mm** of `Y = 0.0 m`, and every welded triangle island must connect to the ground plinth or a grounded island within **5 mm** of real surface geometry (no floating roofs, antennas, or bells).
- **Not-blocky floor**: at least **15.0%** of unique triangle surface area must have normals more than **5 degrees** away from all coordinate axes, and meshes must exhibit at least **18** (`starter`), **24** (`standard`), or **30** (`showcase`) distinct quantized face normal directions.

## Seed calibration

| Plot | Title | Tier | Height | Unique tris | Off-axis area | Distinct normals | Bundle bytes |
|---|---|---|---:|---:|---:|---:|---:|
| `p001` | The Beacon Spire | showcase | 76.0 m | 28,886 | 27.3% | 1,554 | 1,041,116 B |
| `p002` | The Meridian Clock Tower | standard | 54.4 m | 16,694 | 31.8% | 1,328 | 795,257 B |
| `p003` | The Glass Conservatory | standard | 44.2 m | 28,580 | 71.1% | 1,574 | 749,424 B |
| `p013` | The Harbor Lighthouse | starter | 36.3 m | 11,260 | 82.3% | 994 | 325,950 B |
| `p014` | The Observatory Dome | starter | 32.1 m | 11,896 | 92.5% | 1,517 | 396,025 B |
| `p015` | The Spiral Belfry | showcase | 68.4 m | 33,068 | 86.4% | 1,538 | 867,449 B |

Known limitations: geometric checks verify bounds, connectivity, deduplication, and curved surface ratios, but cannot prove architectural taste or detect deliberately hidden non-axis geometry tucked inside an opaque box. The city's steward may remove submissions that game the geometric floor.
