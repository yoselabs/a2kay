import { Fragment, type ReactNode } from "react";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/shared/ui/breadcrumb";

/** One step of a trail: a link (already drawn, so the page chooses router or plain), or the current page when `link` is absent. */
export interface Crumb {
  key: string;
  label: string;
  link?: ReactNode;
}

/** The trail above a page: each step a link, the last the current page. */
export function Crumbs({ trail }: { trail: Crumb[] }) {
  return (
    <Breadcrumb aria-label="Breadcrumb" className="mb-1">
      <BreadcrumbList className="gap-2 text-sm text-soft sm:gap-2">
        {trail.map((step, n) => (
          <Fragment key={step.key}>
            {n > 0 ? <BreadcrumbSeparator>/</BreadcrumbSeparator> : null}
            <BreadcrumbItem>
              {step.link ? (
                <BreadcrumbLink asChild>{step.link}</BreadcrumbLink>
              ) : (
                <BreadcrumbPage>{step.label}</BreadcrumbPage>
              )}
            </BreadcrumbItem>
          </Fragment>
        ))}
      </BreadcrumbList>
    </Breadcrumb>
  );
}
