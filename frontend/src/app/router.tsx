import { createRootRoute, createRoute, createRouter, Outlet } from "@tanstack/react-router";
import { EntityPage } from "@/areas/entity/page";
import { KindListPage } from "@/areas/kind-list/page";
import { OverviewPage } from "@/areas/overview/page";
import { PalettePage } from "@/areas/palette/page";
import { RouteError, RouteNotFound } from "@/shared/components/api-error";
import { PageTitle } from "@/shared/components/headings";
import { Tile } from "@/shared/components/tile";
import { TooltipProvider } from "@/shared/ui/tooltip";
import { Shell } from "./shell";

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
      <PageTitle>Work</PageTitle>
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
