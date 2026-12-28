import { Fragment, type ReactElement } from "react";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/shared/ui/breadcrumb";

export interface Crumb {
  key: string;
  label: string;
  link?: ReactElement;
}

export function Crumbs({ trail }: { trail: Crumb[] }) {
  return (
    <Breadcrumb aria-label="Breadcrumb" className="mb-1">
      <BreadcrumbList className="gap-2 text-sm text-soft sm:gap-2">
        {trail.map((step, n) => (
          <Fragment key={step.key}>
            {n > 0 ? <BreadcrumbSeparator>/</BreadcrumbSeparator> : null}
            <BreadcrumbItem>
              {step.link ? <BreadcrumbLink render={step.link} /> : <BreadcrumbPage>{step.label}</BreadcrumbPage>}
            </BreadcrumbItem>
          </Fragment>
        ))}
      </BreadcrumbList>
    </Breadcrumb>
  );
}
