import { FOCUS_RING } from "@/shared/components/link";
import { cn } from "@/shared/lib/utils";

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
