/**
 * Detect strictly interior background islands inside a foreground mask (e.g. mug handle or
 * headphone arch openings) without erasing bright details touching the outer silhouette.
 * Returns pixel coordinates [x, y] to erase, or empty array when none are found.
 */
export function findEnclosedBackgroundHolePixels(
  photo: ImageData,
  mask: ImageData,
): Uint8Array {
  const { width, height } = mask;
  const total = width * height;
  const out = new Uint8Array(total);
  if (width < 20 || height < 20) return out;

  const fg = new Uint8Array(total);
  let fgCount = 0;
  let bgR = 0;
  let bgG = 0;
  let bgB = 0;
  let bgCount = 0;

  for (let i = 0; i < total; i++) {
    const a = mask.data[4 * i] ?? 0;
    if (a >= 128) {
      fg[i] = 1;
      fgCount++;
    } else if (a <= 16) {
      bgR += photo.data[4 * i] ?? 0;
      bgG += photo.data[4 * i + 1] ?? 0;
      bgB += photo.data[4 * i + 2] ?? 0;
      bgCount++;
    }
  }
  if (fgCount < 200 || bgCount < 100) return out;
  bgR /= bgCount;
  bgG /= bgCount;
  bgB /= bgCount;

  // Erode foreground by 3 pixels so outer borders are never touched.
  const interior = new Uint8Array(total);
  for (let y = 3; y < height - 3; y++) {
    for (let x = 3; x < width - 3; x++) {
      let solid = 1;
      for (let dy = -3; dy <= 3 && solid; dy++) {
        for (let dx = -3; dx <= 3; dx++) {
          if (!fg[(y + dy) * width + (x + dx)]) {
            solid = 0;
            break;
          }
        }
      }
      interior[y * width + x] = solid;
    }
  }

  const candidate = new Uint8Array(total);
  for (let i = 0; i < total; i++) {
    if (!interior[i]) continue;
    const dr = (photo.data[4 * i] ?? 0) - bgR;
    const dg = (photo.data[4 * i + 1] ?? 0) - bgG;
    const db = (photo.data[4 * i + 2] ?? 0) - bgB;
    if (Math.hypot(dr, dg, db) <= 28) {
      candidate[i] = 1;
    }
  }

  // Connected components via BFS; accept enclosed islands between 0.08% and 28% of fgCount.
  const visited = new Uint8Array(total);
  const queue = new Int32Array(total);
  const minArea = Math.max(16, Math.floor(fgCount * 0.0008));
  const maxArea = Math.floor(fgCount * 0.28);

  for (let start = 0; start < total; start++) {
    if (!candidate[start] || visited[start]) continue;
    let head = 0;
    let tail = 0;
    queue[tail++] = start;
    visited[start] = 1;
    let touchesGuard = false;

    while (head < tail) {
      const idx = queue[head++]!;
      const x = idx % width;
      const y = (idx - x) / width;
      if (x <= 4 || x >= width - 5 || y <= 4 || y >= height - 5) {
        touchesGuard = true;
      }
      const neighbors = [idx - 1, idx + 1, idx - width, idx + width];
      for (const n of neighbors) {
        if (n >= 0 && n < total && candidate[n] && !visited[n]) {
          visited[n] = 1;
          queue[tail++] = n;
        }
      }
    }

    if (!touchesGuard && tail >= minArea && tail <= maxArea) {
      for (let k = 0; k < tail; k++) {
        out[queue[k]!] = 1;
      }
    }
  }

  return out;
}
