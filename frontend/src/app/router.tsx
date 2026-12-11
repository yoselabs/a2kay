import { createRootRoute, createRoute, createRouter, Outlet } from "@tanstack/react-router";
import { EntityPage } from "@/areas/entity/page";
import { KindListPage } from "@/areas/kind-list/page";
import { KitPage } from "@/areas/kit/page";
import { OverviewPage } from "@/areas/overview/page";
import { parseWorkSearch } from "@/areas/work/lib/selection";
import { WorkPage } from "@/areas/work/page";
import { RouteError, RouteNotFound } from "@/shared/components/api-error";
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
const kitRoute = createRoute({ getParentRoute: () => rootRoute, path: "/kit", component: KitPage });
// The selected entity and the board's kind live in the address (`?sel=<ref>&kind=<name>`), so a reload keeps them.
const workRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/work",
  validateSearch: parseWorkSearch,
  component: WorkPage,
});
const kindRoute = createRoute({ getParentRoute: () => rootRoute, path: "/k/$kind", component: KindListPage });
const entityRoute = createRoute({ getParentRoute: () => rootRoute, path: "/e/$kind/$id", component: EntityPage });
const routeTree = rootRoute.addChildren([indexRoute, kitRoute, workRoute, kindRoute, entityRoute]);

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
