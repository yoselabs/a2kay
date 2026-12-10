import { Moon, Sun } from "lucide-react";
import { useTheme } from "@/shared/lib/theme";
import { Button } from "@/shared/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/shared/ui/tooltip";

const TOGGLE =
  "size-[32px] rounded-lg p-[8px] text-foreground shadow-clay-s hover:bg-secondary active:bg-muted active:shadow-press [&_svg:not([class*='size-'])]:size-[16px]";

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
