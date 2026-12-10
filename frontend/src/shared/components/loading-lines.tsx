import { Skeleton } from "@/shared/ui/skeleton";

const WIDTHS = ["w-2/5", "w-full", "w-11/12", "w-4/5", "w-3/5"];

/** Placeholder bars that keep the height of what is coming: a title bar, then lines of falling length. */
export function LoadingLines({ lines = 5 }: { lines?: number }) {
  return (
    <div aria-hidden data-slot="loading-lines" className="grid gap-3">
      {Array.from({ length: lines }, (_, n) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: a fixed, never-reordered list of bars
        <Skeleton key={n} className={`${n === 0 ? "h-5.5" : "h-3"} ${WIDTHS[n % WIDTHS.length]} bg-muted`} />
      ))}
    </div>
  );
}
