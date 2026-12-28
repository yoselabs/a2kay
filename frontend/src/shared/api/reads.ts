import { useQueries } from "@tanstack/react-query";
import { getGraphQueryQueryOptions, useGraphQueryInfinite } from "@/gen/api/graph/graph";
import type { GraphQueryArgs } from "@/gen/valibot/index.valibot";

export const useFinds = (queries: GraphQueryArgs[]) =>
  useQueries({ queries: queries.map((args) => getGraphQueryQueryOptions(args)) });

export const useFindPages = (args: Omit<GraphQueryArgs, "cursor">) =>
  useGraphQueryInfinite(args, {
    query: { initialPageParam: undefined, getNextPageParam: (last) => last.next_cursor || undefined },
  });
