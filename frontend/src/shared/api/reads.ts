import { useQueries } from "@tanstack/react-query";
import { getGraphQueryQueryOptions, useGraphQueryInfinite } from "@/gen/api/graph/graph";
import type { GraphQueryArgs } from "@/gen/valibot/index.valibot";

// The typed hooks are generated (`@/gen/api/<tag>/<tag>`, ADR 0100) and validated by `mutator.ts`; areas import them from there.
// What stays here is what Orval does not write: a hook over several queries, and the cursor wiring of an infinite one.

/** Several `find`s, each its own query: one that fails or waits leaves the others alone (a page of independent blocks). */
export const useFinds = (queries: GraphQueryArgs[]) =>
  useQueries({ queries: queries.map((args) => getGraphQueryQueryOptions(args)) });

/**
 * One `find` read page after page by its cursor: `fetchNextPage` asks for the next while `hasNextPage` (`next_cursor` is set).
 * Orval writes a configured `getNextPageParam` as a string, so it is passed here.
 */
export const useFindPages = (args: Omit<GraphQueryArgs, "cursor">) =>
  useGraphQueryInfinite(args, {
    query: { initialPageParam: undefined, getNextPageParam: (last) => last.next_cursor || undefined },
  });
