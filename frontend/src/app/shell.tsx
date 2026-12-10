import { Link } from "@tanstack/react-router";
import { type ReactNode, useEffect, useRef } from "react";
import { Input } from "@/shared/ui/input";
import { ThemeToggle } from "./theme-toggle";
import "./shell.css";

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

/** The chrome around every page: skip link, the bar (pages, search, theme), and the page's own `main`. */
export function Shell({ children }: { children: ReactNode }) {
  const box = useSearchShortcut();
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <div className="page">
        <header className="hd">
          <div className="bar">
            <span className="brand">
              a<i>2</i>kay
            </span>
            <nav aria-label="Pages">
              <Link to="/" activeOptions={{ exact: true }} activeProps={{ "aria-current": "page" }}>
                Overview
              </Link>
              <Link to="/work" activeProps={{ "aria-current": "page" }}>
                Work
              </Link>
              <Link to="/palette" activeProps={{ "aria-current": "page" }}>
                Palette
              </Link>
            </nav>
            <span className="sp" />
            <div className="srch">
              <Input
                ref={box}
                type="search"
                aria-label="Search the vault"
                placeholder="Search the vault"
                onKeyDown={(event) => {
                  if (event.key === "Escape") event.currentTarget.blur();
                }}
              />
              <kbd aria-hidden>/</kbd>
            </div>
            <ThemeToggle />
          </div>
        </header>
        <main id="main" tabIndex={-1}>
          {children}
        </main>
      </div>
    </>
  );
}
