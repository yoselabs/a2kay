import { queryOptions, useInfiniteQuery, useQueries, useQuery } from "@tanstack/react-query";
import type * as v from "valibot";
import {
  vActivityResult,
  vEntityRead,
  vFindBatchResult,
  vFindPage,
  type vGraphQueryArgs,
  type vGraphRecentArgs,
  vHealthResult,
  vInstanceInfo,
  vPageRecentRow,
  vProblemsDigest,
  vSearchPage,
  type vSearchSearchArgs,
  vValidateVaultReport,
} from "@/gen/valibot.gen";
import { apiGet, apiPost } from "./client";

// One typed hook per read verb (ADR 0098). Arguments are the generated input types, so a misspelt field is a compile error;
// replies are parsed by the generated schema in `apiGet` / `apiPost`. No hook names a kind (ADR 0082): the kind is an argument.

type FindArgs = v.InferInput<typeof vGraphQueryArgs>;
type RecentArgs = v.InferInput<typeof vGraphRecentArgs>;
type SearchArgs = v.InferInput<typeof vSearchSearchArgs>;
export type EntityReadOptions = { section?: string; aspect?: string; outline?: boolean; full?: boolean };

/** What a page may live with before it asks again: the vault changes by the minute, not by the second. */
const FRESH = 15_000;

const recentOptions = (args: RecentArgs = {}) =>
  queryOptions({
    queryKey: ["graph_recent", args],
    queryFn: ({ signal }) => apiPost("graph_recent", vPageRecentRow, args, signal),
    staleTime: FRESH,
  });
export const useRecent = (args: RecentArgs = {}) => useQuery(recentOptions(args));

const activityOptions = () =>
  queryOptions({
    queryKey: ["graph_activity"],
    queryFn: ({ signal }) => apiGet("graph_activity", vActivityResult, {}, signal),
    staleTime: FRESH,
  });
export const useActivity = () => useQuery(activityOptions());

const findOptions = (args: FindArgs) =>
  queryOptions({
    queryKey: ["find", args],
    queryFn: ({ signal }) => apiPost("graph_query", vFindPage, args, signal),
    staleTime: FRESH,
  });
export const useFind = (args: FindArgs) => useQuery(findOptions(args));

/** Several `find`s, each its own query: one that fails or waits leaves the others alone (a page of independent blocks). */
export const useFinds = (queries: FindArgs[]) => useQueries({ queries: queries.map(findOptions) });

/** One `find` read page after page by its cursor: `fetchNextPage` asks for the next while `hasNextPage` (`next_cursor` is set). */
export const useFindPages = (args: Omit<FindArgs, "cursor">) =>
  useInfiniteQuery({
    queryKey: ["find_pages", args],
    queryFn: ({ pageParam, signal }) =>
      apiPost("graph_query", vFindPage, pageParam ? { ...args, cursor: pageParam } : args, signal),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor || undefined,
    staleTime: FRESH,
  });

/** Several `find`s in one call, answered in the order sent (`queries`). */
const findBatchOptions = (queries: FindArgs[]) =>
  queryOptions({
    queryKey: ["find_batch", queries],
    queryFn: ({ signal }) => apiPost("graph_query_2", vFindBatchResult, { queries }, signal),
    staleTime: FRESH,
  });
export const useFindBatch = (queries: FindArgs[]) => useQuery(findBatchOptions(queries));

const entityOptions = (ref: string, options: EntityReadOptions = {}) =>
  queryOptions({
    queryKey: ["entity_read", ref, options],
    queryFn: ({ signal }) => apiGet("entity_read", vEntityRead, { ref, ...options }, signal),
    staleTime: FRESH,
  });
/** One entity by its `<kind>/<id>` ref. A private ref is refused with the typed `private_withheld` error, not a stub. */
export const useEntity = (ref: string, options: EntityReadOptions = {}) => useQuery(entityOptions(ref, options));

const healthOptions = () =>
  queryOptions({
    queryKey: ["admin_health"],
    queryFn: ({ signal }) => apiGet("admin_health", vHealthResult, {}, signal),
    staleTime: FRESH,
  });
export const useHealth = () => useQuery(healthOptions());

const instanceOptions = () =>
  queryOptions({
    queryKey: ["admin_instance_info"],
    queryFn: ({ signal }) => apiGet("admin_instance_info", vInstanceInfo, {}, signal),
    staleTime: FRESH,
  });
/** The instance's name and how many entities it holds (`node_count`, 0 for an empty vault). */
export const useInstanceInfo = () => useQuery(instanceOptions());

const doctorOptions = () =>
  queryOptions({
    queryKey: ["graph_doctor"],
    queryFn: ({ signal }) => apiGet("graph_doctor", vValidateVaultReport, {}, signal),
    staleTime: 60_000,
  });
/** The full lint of every file: O(vault). Fetch it on demand (a detail page), never for the Overview, which reads `useProblems`. */
export const useDoctor = (enabled = true) => useQuery({ ...doctorOptions(), enabled });

const problemsOptions = () =>
  queryOptions({
    queryKey: ["admin_problems"],
    queryFn: ({ signal }) => apiGet("admin_problems", vProblemsDigest, {}, signal),
    staleTime: FRESH,
  });
export const useProblems = () => useQuery(problemsOptions());

const searchOptions = (args: SearchArgs) =>
  queryOptions({
    queryKey: ["search", args],
    queryFn: ({ signal }) => apiPost("search_search", vSearchPage, args, signal),
    staleTime: FRESH,
  });
/** A typed query; an empty one is not sent. */
export const useSearch = (args: SearchArgs) =>
  useQuery({ ...searchOptions(args), enabled: args.query.trim().length > 0 });
