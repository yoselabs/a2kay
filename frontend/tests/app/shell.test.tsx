import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "@/app/app";
import { Server } from "../steps/server";

beforeEach(() => {
  window.history.replaceState({}, "", "/ui/kit");
  new Server().install();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("shows job and silent-peer warnings on every page and clears them after recovery", async () => {
  const warnings = [
    {
      subject: "read-the-call",
      code: "budget_refused",
      since: "2026-12-26T10:00:00Z",
      reason: "no daily limit on this machine",
      fix: "set llm.daily_attempt_limits.read-the-call",
      message:
        "read-the-call has waited 3 days: no daily limit on this machine; set llm.daily_attempt_limits.read-the-call",
    },
    {
      subject: "island",
      code: "peer:island:silent",
      since: "2026-12-26T10:00:00Z",
      reason: "island has been silent since 2026-12-26T10:00:00Z",
      fix: "git push origin --delete refs/a2kay/status/island",
      message:
        "island has been silent since 2026-12-26T10:00:00Z; check that server; to retire it permanently, run git push origin --delete refs/a2kay/status/island",
    },
  ];
  const server = new Server().answer("meta_intro", { warnings }).install();
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  render(<App />);
  const banner = await screen.findByRole("status", { name: "Server warnings" });
  for (const warning of warnings) {
    expect(banner.textContent).toContain(warning.message);
  }
  server.answer("meta_intro", {});
  const calls = server.asked("meta_intro").length;
  await act(() => vi.advanceTimersByTimeAsync(299_999));
  expect(server.asked("meta_intro")).toHaveLength(calls);
  await act(() => vi.advanceTimersByTimeAsync(1));
  await waitFor(() => expect(screen.queryByRole("status", { name: "Server warnings" })).toBeNull());
});

it("renders the shell", async () => {
  render(<App />);
  expect((await screen.findByRole("banner")).textContent).toContain("a2kay");
});

it("the first link on every page is a skip link to the main region", async () => {
  render(<App />);
  const skip = await screen.findByRole("link", { name: "Skip to content" });
  expect(skip.getAttribute("href")).toBe("#main");
  expect(document.getElementById("main")?.tagName).toBe("MAIN");
  expect(document.querySelectorAll("main")).toHaveLength(1);
  expect(document.body.querySelector("a")).toBe(skip);
});

it("a slash typed in a text field is a character, not the shortcut", async () => {
  render(<App />);
  const box = await screen.findByRole("searchbox", { name: "Search the vault" });
  box.focus();
  const proceeded = fireEvent.keyDown(box, { key: "/" });
  expect(proceeded).toBe(true);
  expect(document.activeElement).toBe(box);
});

it("a slash with a modifier is the browser's, and focus stays", async () => {
  render(<App />);
  const box = await screen.findByRole("searchbox", { name: "Search the vault" });
  for (const mod of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }]) {
    expect(fireEvent.keyDown(document.body, { key: "/", ...mod })).toBe(true);
  }
  expect(document.activeElement).not.toBe(box);
  expect(fireEvent.keyDown(document.body, { key: "/" })).toBe(false);
  expect(document.activeElement).toBe(box);
});

it("Escape in the box leaves it; another key keeps it", async () => {
  render(<App />);
  const box = await screen.findByRole("searchbox", { name: "Search the vault" });
  box.focus();
  fireEvent.keyDown(box, { key: "a" });
  expect(document.activeElement).toBe(box);
  fireEvent.keyDown(box, { key: "Escape" });
  expect(document.activeElement).not.toBe(box);
});

it("the sticky bar covers the gap above it, so scrolled content does not show through", async () => {
  render(<App />);
  const header = await screen.findByRole("banner");
  expect(header.classList).toContain("sticky");
  expect(header.classList).toContain("top-0");
  expect(header.classList).toContain("bg-background");
});

it("the nav marks the current page and the slash hint leaves with focus", async () => {
  render(<App />);
  const box = await screen.findByRole("searchbox", { name: "Search the vault" });
  const hint = box.nextElementSibling;
  expect(hint?.tagName).toBe("KBD");
  expect(box.classList).toContain("peer");
  expect(hint?.classList).toContain("peer-focus:hidden");
});
