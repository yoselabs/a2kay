import { createLink, type LinkComponent } from "@tanstack/react-router";
import { cva, type VariantProps } from "class-variance-authority";
import type * as React from "react";
import { cn } from "@/shared/lib/utils";

export const FOCUS_RING =
  "outline-none focus-visible:border-transparent focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background";

const linkVariants = cva(`rounded-sm decoration-1 underline-offset-3 ${FOCUS_RING}`, {
  variants: {
    tone: {
      link: "text-primary underline",
      quiet: "text-foreground no-underline hover:underline",
    },
  },
  defaultVariants: { tone: "link" },
});

type Tone = VariantProps<typeof linkVariants>;

const RouterAnchor = ({ className, tone, ref, ...props }: React.ComponentProps<"a"> & Tone) => (
  <a ref={ref} data-slot="link" className={cn(linkVariants({ tone }), className)} {...props} />
);

const Created = createLink(RouterAnchor);

export const Link: LinkComponent<typeof RouterAnchor> = (props) => <Created {...props} />;

export function Anchor({ className, tone, ...props }: React.ComponentProps<"a"> & Tone) {
  return <a data-slot="link" className={cn(linkVariants({ tone }), className)} {...props} />;
}
