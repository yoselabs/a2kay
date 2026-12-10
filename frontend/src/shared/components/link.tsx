import { createLink, type LinkComponent } from "@tanstack/react-router";
import { cva, type VariantProps } from "class-variance-authority";
import type * as React from "react";
import { cn } from "@/shared/lib/utils";

/** The one focus ring, Harbor's 2 px accent: the kit's own ring is 3 px at half strength, so every site that shows focus says this one. */
export const FOCUS_RING =
  "outline-none focus-visible:border-transparent focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background";

const linkVariants = cva(`rounded-sm decoration-1 underline-offset-3 ${FOCUS_RING}`, {
  variants: {
    /** `link`: the accent, underlined, for a link inside text. `quiet`: ink, underlined on hover, for a link that is a name. */
    tone: {
      link: "text-primary underline",
      quiet: "text-foreground no-underline hover:underline",
    },
  },
  defaultVariants: { tone: "link" },
});

type Tone = VariantProps<typeof linkVariants>;

/** A link to a page of the web UI that the router knows: typed `to` and `params`, and the ring. */
const RouterAnchor = ({ className, tone, ref, ...props }: React.ComponentProps<"a"> & Tone) => (
  <a ref={ref} data-slot="link" className={cn(linkVariants({ tone }), className)} {...props} />
);

const Created = createLink(RouterAnchor);

export const Link: LinkComponent<typeof RouterAnchor> = (props) => <Created {...props} />;

/** An anchor with the ring: for a plain `href` (an entity page is opened with a full load, `/ui/e/<ref>`) and for text links. */
export function Anchor({ className, tone, ...props }: React.ComponentProps<"a"> & Tone) {
  return <a data-slot="link" className={cn(linkVariants({ tone }), className)} {...props} />;
}
