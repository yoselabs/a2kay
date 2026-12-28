import { screen } from "@testing-library/react";
import { vi } from "vitest";

export class World {
  private unmount: () => void = () => {};
  hues = new Map<string, string>();

  async open(path: string): Promise<void> {
    this.unmount();
    vi.resetModules();
    window.history.replaceState({}, "", path);
    const { render, cleanup } = await import("@testing-library/react");
    const { App } = await import("@/app/app");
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

export function freshBrowser(): void {
  localStorage.clear();
  document.documentElement.classList.remove("dark");
  window.history.replaceState({}, "", "/ui/");
}
