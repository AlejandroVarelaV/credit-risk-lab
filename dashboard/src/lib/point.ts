/** The last published point at or before a month: between two points the count is not published. */
export function pointAt(points: [number, number][], month: number): [number, number] | null {
  let found: [number, number] | null = null;
  for (const p of points) if (p[0] <= month) found = p;
  return found;
}
