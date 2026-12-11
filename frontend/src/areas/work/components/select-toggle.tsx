import { FOCUS_RING } from "@/shared/components/link";
import { cn } from "@/shared/lib/utils";

/**
 * Selects an entity across the attention list and the board. It is a real button laid over its card or row (the title link sits above
 * it), so a click on the card selects, Tab reaches it, Enter and Space press it, and the focus ring wraps the whole card. Its name says
 * what it does; `aria-pressed` says whether it is. Selecting is a view state in the address, never a write.
 */
export function SelectToggle({
  title,
  selected,
  onSelect,
  className,
}: {
  title: string;
  selected: boolean;
  onSelect: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      data-slot="select-toggle"
      aria-pressed={selected}
      onClick={onSelect}
      className={cn("absolute inset-0 cursor-pointer rounded-[inherit]", FOCUS_RING, className)}
    >
      <span className="sr-only">Select {title}</span>
    </button>
  );
}
