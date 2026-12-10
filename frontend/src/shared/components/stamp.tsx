import { kindBucket, stampLetters } from "@/shared/lib/kind";
import { cn } from "@/shared/lib/utils";

/** A kind's stamp: two letters on the hue its id hashes to. Decorative: the kind's name is always printed beside it. */
export function Stamp({ kind, size, className }: { kind: string; size?: "sm" | "lg"; className?: string }) {
  return (
    <span aria-hidden className={cn("stamp", `k${kindBucket(kind)}`, size, className)}>
      {stampLetters(kind)}
    </span>
  );
}

/** A kind's name as a pill in its hue. */
export function KindPill({ kind }: { kind: string }) {
  return <span className={cn("kind", `k${kindBucket(kind)}`)}>{kind}</span>;
}
