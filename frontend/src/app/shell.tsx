import { Link } from "@tanstack/react-router";
import { type ReactNode, useEffect, useRef } from "react";
import { useMetaIntro } from "@/gen/api/meta/meta";
import { FOCUS_RING } from "@/shared/components/link";
import { cn } from "@/shared/lib/utils";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Kbd } from "@/shared/ui/kbd";
import { ThemeToggle } from "./theme-toggle";

function takesText(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))
  );
}

function useSearchShortcut() {
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || takesText(event.target)) {
        return;
      }
      event.preventDefault();
      box.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return box;
}

const NAV_LINK = cn(
  "h-auto rounded-lg px-3.5 py-1.5 font-semibold text-soft text-sm hover:bg-accent aria-[current]:bg-navy aria-[current]:text-on-navy aria-[current]:shadow-(--clay-ink) aria-[current]:hover:bg-navy dark:hover:bg-accent",
  FOCUS_RING,
);
const SEARCH =
  "peer h-auto rounded-lg border-0 bg-muted px-3.5 py-2 text-sm shadow-(--press) placeholder:text-muted-foreground md:text-sm dark:bg-muted focus-visible:ring-0 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-solid focus-visible:outline-ring";

export function Shell({ children }: { children: ReactNode }) {
  const box = useSearchShortcut();
  const health = useMetaIntro({ view: "stats" }, { query: { refetchInterval: 300_000 } });
  return (
    <>
      <a
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-3 focus:z-10 focus:rounded-md focus:bg-navy focus:px-3 focus:py-1.5 focus:font-semibold focus:text-on-navy focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
        href="#main"
      >
        Skip to content
      </a>
      <div className="mx-auto max-w-310">
        <header className="sticky top-0 z-5 mb-4.5 bg-background pt-3 pb-1.5">
          <div className="flex flex-wrap items-center gap-1.5 rounded-[18px] bg-card py-1.75 pr-2 pl-4.5 shadow-(--float)">
            <span className="mr-3.5 font-bold font-serif text-xl tracking-tight">
              a<i className="text-primary not-italic">2</i>kay
            </span>
            <nav aria-label="Pages" className="flex gap-0.5">
              <Button
                variant="ghost"
                className={NAV_LINK}
                render={<Link to="/" activeOptions={{ exact: true }} activeProps={{ "aria-current": "page" }} />}
              >
                Overview
              </Button>
              <Button
                variant="ghost"
                className={NAV_LINK}
                render={<Link to="/work" activeProps={{ "aria-current": "page" }} />}
              >
                Work
              </Button>
              <Button
                variant="ghost"
                className={NAV_LINK}
                render={<Link to="/kit" activeProps={{ "aria-current": "page" }} />}
              >
                Kit
              </Button>
            </nav>
            <span className="flex-1" />
            <div className="relative order-last mr-1.5 mb-1 w-full sm:order-none sm:mb-0 sm:w-70">
              <Input
                ref={box}
                type="search"
                aria-label="Search the vault"
                placeholder="Search the vault"
                className={SEARCH}
                onKeyDown={(event) => {
                  if (event.key === "Escape") {
                    event.currentTarget.blur();
                  }
                }}
              />
              <Kbd
                aria-hidden
                className="absolute top-1/2 right-2.5 h-auto min-w-0 -translate-y-1/2 bg-transparent p-0 font-mono font-semibold text-muted-foreground text-xs peer-focus:hidden"
              >
                /
              </Kbd>
            </div>
            <ThemeToggle />
          </div>
        </header>
        <main id="main" tabIndex={-1} className="animate-page-in focus:outline-none">
          {health.data?.warnings?.length ? (
            <div
              role="status"
              aria-label="Server warnings"
              className="mb-4 rounded-lg border border-warn bg-card p-4 text-foreground"
            >
              <ul className="space-y-2">
                {health.data.warnings.map((warning) => (
                  <li key={`${warning.subject}:${warning.code}`}>{warning.message}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {children}
        </main>
      </div>
    </>
  );
}
