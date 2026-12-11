import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { ApiError } from "@/shared/api/mutator";
import { router } from "./router";

// A refusal the server typed (locked, not found, a bad request) is its answer: asking again will not change it, and the
// block's Retry is how the owner asks again. A call that never got an answer (network) is tried twice more.
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: (count, error) => !(error instanceof ApiError) && count < 2 } },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
