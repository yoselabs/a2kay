import { createRootRoute, createRoute, createRouter, Outlet, redirect } from "@tanstack/react-router";
import { TooltipProvider } from "@/components/ui/tooltip";
import { PalettePage } from "./pages/palette";

const rootRoute = createRootRoute({
  component: () => (
    <TooltipProvider delayDuration={200}>
      <Outlet />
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
const routeTree = rootRoute.addChildren([indexRoute, paletteRoute]);

export const router = createRouter({ routeTree, basepath: "/ui" });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
