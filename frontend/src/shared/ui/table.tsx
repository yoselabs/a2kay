import type * as React from "react";
import { cn } from "@/shared/lib/utils";

/** A table lives on a sheet: hairlines, no pills, 36 px cells (37 px rows with the rule). */
function Table({ className, ...props }: React.ComponentProps<"table">) {
  return <table data-slot="table" className={className} {...props} />;
}

function TableHeader(props: React.ComponentProps<"thead">) {
  return <thead data-slot="table-header" {...props} />;
}

function TableBody(props: React.ComponentProps<"tbody">) {
  return <tbody data-slot="table-body" {...props} />;
}

function TableRow(props: React.ComponentProps<"tr">) {
  return <tr data-slot="table-row" {...props} />;
}

/** `numeric` right-aligns and sets tabular figures. */
function TableHead({ numeric, className, ...props }: React.ComponentProps<"th"> & { numeric?: boolean }) {
  return <th data-slot="table-head" className={cn(numeric && "n", className)} {...props} />;
}

function TableCell({ numeric, className, ...props }: React.ComponentProps<"td"> & { numeric?: boolean }) {
  return <td data-slot="table-cell" className={cn(numeric && "n", className)} {...props} />;
}

export { Table, TableBody, TableCell, TableHead, TableHeader, TableRow };
