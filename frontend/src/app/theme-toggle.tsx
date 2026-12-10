import { Moon, Sun } from "lucide-react";
import { useTheme } from "@/shared/lib/theme";
import { Button } from "@/shared/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/shared/ui/tooltip";

export function ThemeToggle() {
  const { theme, toggle } = useTheme();
  const next = theme === "dark" ? "light" : "dark";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button size="icon" onClick={toggle} aria-label={`Switch to ${next} theme`}>
          {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{next === "dark" ? "Dark theme" : "Light theme"}</TooltipContent>
    </Tooltip>
  );
}
