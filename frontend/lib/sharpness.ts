const MAX_EDGE = 512;
export const BLUR_THRESHOLD = 20;

/** Variance of the 4-neighbour Laplacian over interior grayscale pixels (0–255). */
export function laplacianVariance(gray: Float32Array, width: number, height: number): number | null {
  if (width < 3 || height < 3 || gray.length !== width * height) return null;
  let sum = 0;
  let squares = 0;
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = y * width + x;
      const delta = gray[i - width]! + gray[i + width]! + gray[i - 1]! + gray[i + 1]! - 4 * gray[i]!;
      sum += delta;
      squares += delta * delta;
    }
  }
  const count = (width - 2) * (height - 2);
  return Math.max(0, squares / count - (sum / count) ** 2);
}

export async function photoSharpness(file: File): Promise<number | null> {
  try {
    const bitmap = await createImageBitmap(file);
    try {
      const scale = Math.min(1, MAX_EDGE / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      const width = canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      const height = canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      if (!ctx) return null;
      ctx.drawImage(bitmap, 0, 0, width, height);
      const { data } = ctx.getImageData(0, 0, width, height);
      const gray = new Float32Array(width * height);
      for (let i = 0; i < gray.length; i++) {
        gray[i] = 0.2126 * data[4 * i]! + 0.7152 * data[4 * i + 1]! + 0.0722 * data[4 * i + 2]!;
      }
      return laplacianVariance(gray, width, height);
    } finally {
      bitmap.close();
    }
  } catch {
    return null;
  }
}
