import type { ErrorComponentProps } from "@tanstack/react-router";
import { LockKeyhole, SearchX, TriangleAlert } from "lucide-react";
import { ApiError } from "@/shared/api/mutator";
import { cn } from "@/shared/lib/utils";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Anchor, FOCUS_RING } from "./link";

type Heading = "h1" | "h2" | "h3";

const TILE = "gap-x-3 rounded-(--r) border-0 px-5.5 py-4 shadow-(--clay)";

/** The heading of a tile: a real heading at the level the page gives it (the kit's title is a clamped div). */
function TileTitle({ as: Title, className, ...props }: { as: Heading } & React.ComponentProps<"h2">) {
  return (
    <Title
      className={cn(
        "col-start-2 font-bold font-serif text-foreground text-xl leading-tight tracking-tight",
        Title === "h1" && "text-3xl",
        className,
      )}
      {...props}
    />
  );
}

/** The one failure the owner can end, in words the owner can act on. Every other failure shows the server's own message and hint. */
function Locked({ as }: { as: Heading }) {
  return (
    <Alert role="status" className={TILE}>
      <LockKeyhole />
      <TileTitle as={as}>The vault is locked</TileTitle>
      <AlertDescription className="text-foreground">
        <p>
          The vault is locked by a merge conflict. Reads are refused until the owner resolves it and runs{" "}
          <code className="font-mono text-[0.88em]">a2kay sync</code>.
        </p>
      </AlertDescription>
    </Alert>
  );
}

/**
 * The one view of a failed or refused read (design section 0): the client's `ApiError` as an alert.
 * Locked has no retry (only the owner ends it); not found points back to the pages; anything else shows the server's message and
 * hint with a Retry when the caller can retry (`title` words the heading). `as` is the heading level: `h1` when the error is the page, `h2` or `h3` inside one.
 */
export function ApiErrorView({
  error,
  onRetry,
  as = "h2",
  title = "Something went wrong",
}: {
  error: unknown;
  onRetry?: () => void;
  as?: Heading;
  /** What the heading says for a failure that is not locked or missing: a block names itself ("Recent could not load"). */
  title?: string;
}) {
  const api = error instanceof ApiError ? error : null;
  if (api?.code === "vault_locked") return <Locked as={as} />;
  const message = error instanceof Error ? error.message : String(error);
  if (api?.code === "not_found") {
    return (
      <Alert role="alert" className={TILE}>
        <SearchX />
        <TileTitle as={as}>Not found</TileTitle>
        <AlertDescription className="text-foreground">
          <p>{message}</p>
          {api.hint ? <p className="text-muted-foreground">{api.hint}</p> : null}
          <p>
            Use the search box above, or go to <Anchor href="/ui/">Overview</Anchor>.
          </p>
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <Alert role="alert" variant="destructive" className={TILE}>
      <TriangleAlert />
      <TileTitle as={as}>{title}</TileTitle>
      <AlertDescription className="text-foreground">
        <p>{message}</p>
        {api?.hint ? <p className="text-muted-foreground">{api.hint}</p> : null}
      </AlertDescription>
      {onRetry ? (
        <Button
          variant="outline"
          size="sm"
          className={cn("col-start-2 mt-2 justify-self-start", FOCUS_RING)}
          onClick={onRetry}
        >
          Retry
        </Button>
      ) : null}
    </Alert>
  );
}

/** The router's error view: a page whose load or render threw becomes this, inside the shell. */
export function RouteError({ error, reset }: ErrorComponentProps) {
  return <ApiErrorView error={error} onRetry={reset} as="h1" />;
}

/** The router's view of an address no route owns. */
export function RouteNotFound() {
  return <ApiErrorView error={new ApiError(404, "not_found", "No page lives at this address.")} as="h1" />;
}
