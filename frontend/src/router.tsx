import { createRootRoute, createRoute, createRouter, Outlet, redirect } from "@tanstack/react-router";
import { RouteError, RouteNotFound } from "@/components/api-error";
import { Shell } from "@/components/shell";
import { Tile } from "@/components/ui/surface";
import { TooltipProvider } from "@/components/ui/tooltip";
import { PalettePage } from "./pages/palette";

const rootRoute = createRootRoute({
  component: () => (
    <TooltipProvider delayDuration={200}>
      <Shell>
        <Outlet />
      </Shell>
    </TooltipProvider>
  ),
});
const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  beforeLoad: () => {
    throw redirect({ to: "/palette" });
  },
});
const paletteRoute = createRoute({ getParentRoute: () => rootRoute, path: "/palette", component: PalettePage });
// The Work page is its own ticket; the bar already names it, so its address answers.
const workRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/work",
  component: () => (
    <>
      <h1 className="title">Work</h1>
      <Tile>This page is not built yet.</Tile>
    </>
  ),
});
const routeTree = rootRoute.addChildren([indexRoute, paletteRoute, workRoute]);

export const router = createRouter({
  routeTree,
  basepath: "/ui",
  defaultErrorComponent: RouteError,
  defaultNotFoundComponent: RouteNotFound,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
