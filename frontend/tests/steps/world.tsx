// The UI scenarios' world: one page at a time, opened the way the owner's browser opens it. A scenario is a closure over one `World`.
import { screen } from "@testing-library/react";
import { vi } from "vitest";

export class World {
  private unmount: () => void = () => {};
  /** Hue class (`k0`..`k7`) a stamp had when last read, by kind. */
  hues = new Map<string, string>();

  /** A fresh page load at `path`: module state (the theme store) starts again from what the browser kept in localStorage. */
  async open(path: string): Promise<void> {
    this.unmount();
    vi.resetModules();
    window.history.replaceState({}, "", path);
    const { render, cleanup } = await import("@testing-library/react");
    const { App } = await import("../../src/app");
    render(<App />);
    this.unmount = cleanup;
    await screen.findByRole("heading", { level: 1 });
  }

  close(): void {
    this.unmount();
    this.unmount = () => {};
    this.hues.clear();
  }
}

/** Every scenario starts on a browser that has never seen the app. */
export function freshBrowser(): void {
  localStorage.clear();
  document.documentElement.classList.remove("dark");
  window.history.replaceState({}, "", "/ui/");
}
