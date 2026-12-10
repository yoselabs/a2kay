import { createRootRoute, createRoute, createRouter, Outlet } from "@tanstack/react-router";
import { RouteError, RouteNotFound } from "@/components/api-error";
import { Shell } from "@/components/shell";
import { Tile } from "@/components/ui/surface";
import { TooltipProvider } from "@/components/ui/tooltip";
import { EntityPage } from "./pages/entity";
import { KindListPage } from "./pages/kind-list";
import { OverviewPage } from "./pages/overview";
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
  component: OverviewPage,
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
const kindRoute = createRoute({ getParentRoute: () => rootRoute, path: "/k/$kind", component: KindListPage });
const entityRoute = createRoute({ getParentRoute: () => rootRoute, path: "/e/$kind/$id", component: EntityPage });
const routeTree = rootRoute.addChildren([indexRoute, paletteRoute, workRoute, kindRoute, entityRoute]);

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
