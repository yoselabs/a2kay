/** Placeholder bars that keep the height of what is coming. */
export function Skeleton({ lines = 5 }: { lines?: number }) {
  return (
    <div data-slot="skeleton" aria-hidden className="skel">
      {Array.from({ length: lines }, (_, n) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: a fixed, never-reordered list of bars
        <i key={n} />
      ))}
    </div>
  );
}
