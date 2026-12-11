import { Moon, Sun } from "lucide-react";
import { FOCUS_RING } from "@/shared/components/link";
import { useTheme } from "@/shared/lib/theme";
import { cn } from "@/shared/lib/utils";
import { Button } from "@/shared/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/shared/ui/tooltip";

const TOGGLE = cn(
  "size-8 rounded-lg p-2 text-foreground shadow-(--clay-s) hover:bg-secondary active:bg-muted active:shadow-(--press)",
  FOCUS_RING,
);

export function ThemeToggle() {
  const { theme, toggle } = useTheme();
  const next = theme === "dark" ? "light" : "dark";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="secondary"
          size="icon"
          className={TOGGLE}
          onClick={toggle}
          aria-label={`Switch to ${next} theme`}
        >
          {theme === "dark" ? <Sun /> : <Moon />}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{next === "dark" ? "Dark theme" : "Light theme"}</TooltipContent>
    </Tooltip>
  );
}
