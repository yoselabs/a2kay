import type { ReactNode } from "react";
import { ApiErrorView } from "@/components/api-error";
import { Skeleton } from "@/components/ui/skeleton";
import { Tile } from "@/components/ui/surface";

/** What a block needs of a read: the data when it came, how it failed, and a way to ask again (a `useQuery` result fits). */
export interface BlockQuery<T> {
  data: T | undefined;
  error: unknown;
  isError: boolean;
  isFetching: boolean;
  refetch: () => unknown;
}

/** Two reads that one block needs, as one: its data when both came, the first failure, and a refetch of what failed. */
export function both<A, B>(a: BlockQuery<A>, b: BlockQuery<B>): BlockQuery<[A, B]> {
  return {
    data: a.data !== undefined && b.data !== undefined ? [a.data, b.data] : undefined,
    error: a.error ?? b.error,
    isError: a.isError || b.isError,
    isFetching: a.isFetching || b.isFetching,
    refetch: () => Promise.all([a.isError ? a.refetch() : null, b.isError ? b.refetch() : null]),
  };
}

/** A read seen through `pick`: the same state and refetch, its data (once it came) as `pick` makes it (a paged read's pages as rows). */
export function mapped<T, U>(query: BlockQuery<T>, pick: (data: T) => U): BlockQuery<U> {
  return {
    data: query.data === undefined ? undefined : pick(query.data),
    error: query.error,
    isError: query.isError,
    isFetching: query.isFetching,
    refetch: query.refetch,
  };
}

/**
 * One block of a page that owns its read (design section 0): a skeleton the height of what is coming, then the data, or its own
 * error tile ("<label> could not load", the server's message and hint, Retry). A block that fails leaves the others alone.
 */
export function Block<T>({
  query,
  label,
  lines = 5,
  children,
}: {
  query: BlockQuery<T>;
  label: string;
  lines?: number;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) return children(query.data);
  if (query.isError && !query.isFetching) {
    return (
      <ApiErrorView
        error={query.error}
        onRetry={() => {
          void query.refetch();
        }}
        as="h3"
        title={`${label} could not load`}
      />
    );
  }
  return (
    <Tile>
      <Skeleton lines={lines} />
    </Tile>
  );
}
