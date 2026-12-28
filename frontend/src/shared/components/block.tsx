import type { ReactNode } from "react";
import { ApiErrorView } from "./api-error";
import { LoadingLines } from "./loading-lines";
import { Tile } from "./tile";

export interface BlockQuery<T> {
  data: T | undefined;
  error: unknown;
  isError: boolean;
  isFetching: boolean;
  refetch: () => unknown;
}

export function both<A, B>(a: BlockQuery<A>, b: BlockQuery<B>): BlockQuery<[A, B]> {
  return {
    data: a.data !== undefined && b.data !== undefined ? [a.data, b.data] : undefined,
    error: a.error ?? b.error,
    isError: a.isError || b.isError,
    isFetching: a.isFetching || b.isFetching,
    refetch: () => Promise.all([a.isError ? a.refetch() : null, b.isError ? b.refetch() : null]),
  };
}

export function mapped<T, U>(query: BlockQuery<T>, pick: (data: T) => U): BlockQuery<U> {
  return {
    data: query.data === undefined ? undefined : pick(query.data),
    error: query.error,
    isError: query.isError,
    isFetching: query.isFetching,
    refetch: query.refetch,
  };
}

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
      <LoadingLines lines={lines} />
    </Tile>
  );
}
