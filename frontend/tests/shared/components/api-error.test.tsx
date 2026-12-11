import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError } from "@/shared/api/mutator";
import { ApiErrorView, RouteError, RouteNotFound } from "@/shared/components/api-error";

afterEach(cleanup);

it("a locked vault is one fixed tile: what happened, what ends it, and no retry", () => {
  render(<ApiErrorView error={new ApiError(503, "vault_locked", "locked")} onRetry={() => {}} />);
  expect(screen.getByRole("heading", { level: 2, name: "The vault is locked" })).toBeTruthy();
  expect(screen.getByText(/merge conflict/).textContent).toContain("a2kay sync");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("a missing entity says what was not found, with the server's words and a way on", () => {
  render(<ApiErrorView error={new ApiError(404, "not_found", "No entity kind-a/item-1.", "Try find.")} />);
  expect(screen.getByRole("heading", { name: "Not found" })).toBeTruthy();
  expect(screen.getByText("No entity kind-a/item-1.")).toBeTruthy();
  expect(screen.getByText("Try find.")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Overview" }).getAttribute("href")).toBe("/ui/");
});

it("any other refusal shows the server's message and hint, and a Retry that retries", () => {
  const retry = vi.fn();
  render(<ApiErrorView error={new ApiError(400, "bad_request", "Bad input.", "Pass a ref.")} onRetry={retry} />);
  expect(screen.getByRole("heading", { name: "Something went wrong" })).toBeTruthy();
  expect(screen.getByText("Bad input.")).toBeTruthy();
  expect(screen.getByText("Pass a ref.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(retry).toHaveBeenCalledTimes(1);
});

it("an error that is not the API's shows its message; with no way to retry it offers none", () => {
  render(<ApiErrorView error={new Error("the wire moved")} />);
  expect(screen.getByText("the wire moved")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

it("a thrown value that is no error still reads as something", () => {
  render(<ApiErrorView error="boom" as="h3" />);
  expect(screen.getByRole("heading", { level: 3, name: "Something went wrong" })).toBeTruthy();
  expect(screen.getByText("boom")).toBeTruthy();
});

const mount = (path: string) => {
  const root = createRootRoute({ notFoundComponent: RouteNotFound });
  const boom = createRoute({
    getParentRoute: () => root,
    path: "/boom",
    component: () => {
      throw new ApiError(500, "internal", "Exploded.", "Look at the log.");
    },
  });
  const router = createRouter({
    routeTree: root.addChildren([boom]),
    history: createMemoryHistory({ initialEntries: [path] }),
    defaultErrorComponent: RouteError,
  });
  return render(<RouterProvider router={router} />);
};

it("a page whose render throws shows the error view as the page, with the page title level", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  mount("/boom");
  expect(await screen.findByRole("heading", { level: 1, name: "Something went wrong" })).toBeTruthy();
  expect(screen.getByText("Exploded.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
});

it("an address with no page shows the not-found view as the page", async () => {
  mount("/nowhere");
  expect(await screen.findByRole("heading", { level: 1, name: "Not found" })).toBeTruthy();
  expect(screen.getByText("No page lives at this address.")).toBeTruthy();
});

it("a block words its own heading for a failure, but a locked vault keeps its fixed one", () => {
  render(<ApiErrorView error={new ApiError(400, "bad_request", "Bad input.")} title="Recent could not load" />);
  expect(screen.getByRole("heading", { name: "Recent could not load" })).toBeTruthy();
  cleanup();
  render(<ApiErrorView error={new ApiError(503, "vault_locked", "locked")} title="Recent could not load" />);
  expect(screen.getByRole("heading", { name: "The vault is locked" })).toBeTruthy();
});
