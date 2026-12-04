// Screen-space label declutter. Pure: takes label rectangles, returns the ids that may show.
// plates: [{ id, x, y, w, h, depth, pinned }] where (x, y) is the label's bottom-centre anchor in
// pixels and depth grows with distance from the camera. Nearer labels win; a pinned (selected)
// label always shows. A label that would overlap one already placed is hidden.
export function declutterPlates(plates, { gap = 4 } = {}) {
  const order = [...(plates ?? [])].sort((a, b) => (Number(Boolean(b.pinned)) - Number(Boolean(a.pinned))) || (a.depth - b.depth));
  const placed = [];
  const visible = new Set();
  for (const p of order) {
    const rect = { l: p.x - p.w / 2 - gap, r: p.x + p.w / 2 + gap, t: p.y - p.h - gap, b: p.y + gap };
    const hit = placed.some((q) => rect.l < q.r && rect.r > q.l && rect.t < q.b && rect.b > q.t);
    if (hit && !p.pinned) continue;
    placed.push(rect);
    visible.add(p.id);
  }
  return visible;
}
