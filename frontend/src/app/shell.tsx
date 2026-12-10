import { Link } from "@tanstack/react-router";
import { type ReactNode, useEffect, useRef } from "react";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Kbd } from "@/shared/ui/kbd";
import { ThemeToggle } from "./theme-toggle";

/** A field that takes typed text: a `/` pressed in one is a character, not the shortcut. */
function takesText(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))
  );
}

/** `/` focuses the search box from anywhere on the page (the one global shortcut); `Esc` in the box leaves it. */
function useSearchShortcut() {
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || takesText(event.target)) return;
      event.preventDefault();
      box.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return box;
}

// The shell is drawn in px (the root is 15px, so rem-based spacing would drift off the design).
const NAV_LINK =
  "h-auto rounded-lg px-[14px] py-[6px] text-[14px] font-semibold text-soft hover:bg-accent dark:hover:bg-accent aria-[current]:bg-navy aria-[current]:text-on-navy aria-[current]:shadow-clay-ink aria-[current]:hover:bg-navy";
const SEARCH =
  "peer h-auto rounded-lg border-0 bg-muted px-[14px] py-[8px] text-[14px] shadow-press placeholder:text-muted-foreground md:text-[14px] dark:bg-muted focus-visible:ring-0 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-solid focus-visible:outline-ring";

/** The chrome around every page: skip link, the bar (pages, search, theme), and the page's own `main`. */
export function Shell({ children }: { children: ReactNode }) {
  const box = useSearchShortcut();
  return (
    <>
      <a
        className="sr-only focus:not-sr-only focus:absolute focus:top-[8px] focus:left-[12px] focus:z-[9] focus:rounded-md focus:bg-navy focus:px-[12px] focus:py-[6px] focus:font-semibold focus:text-on-navy"
        href="#main"
      >
        Skip to content
      </a>
      <div className="mx-auto max-w-[1240px]">
        <header className="sticky top-0 z-[5] mb-[18px] bg-background pt-[12px] pb-[6px]">
          <div className="flex items-center gap-[6px] rounded-bar bg-card py-[7px] pr-[8px] pl-[18px] shadow-float">
            <span className="mr-[14px] font-bold font-serif text-[19px] tracking-[-0.01em]">
              a<i className="text-primary not-italic">2</i>kay
            </span>
            <nav aria-label="Pages" className="flex gap-[2px]">
              <Button asChild variant="ghost" className={NAV_LINK}>
                <Link to="/" activeOptions={{ exact: true }} activeProps={{ "aria-current": "page" }}>
                  Overview
                </Link>
              </Button>
              <Button asChild variant="ghost" className={NAV_LINK}>
                <Link to="/work" activeProps={{ "aria-current": "page" }}>
                  Work
                </Link>
              </Button>
              <Button asChild variant="ghost" className={NAV_LINK}>
                <Link to="/palette" activeProps={{ "aria-current": "page" }}>
                  Palette
                </Link>
              </Button>
            </nav>
            <span className="flex-1" />
            <div className="relative mr-[6px] w-[280px]">
              <Input
                ref={box}
                type="search"
                aria-label="Search the vault"
                placeholder="Search the vault"
                className={SEARCH}
                onKeyDown={(event) => {
                  if (event.key === "Escape") event.currentTarget.blur();
                }}
              />
              <Kbd
                aria-hidden
                className="absolute top-1/2 right-[10px] h-auto min-w-0 -translate-y-1/2 bg-transparent p-0 font-mono font-semibold text-[11px] text-muted-foreground peer-focus:hidden"
              >
                /
              </Kbd>
            </div>
            <ThemeToggle />
          </div>
        </header>
        <main id="main" tabIndex={-1} className="focus:outline-none">
          {children}
        </main>
      </div>
    </>
  );
}
