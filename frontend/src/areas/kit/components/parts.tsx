import { Inbox, Search, TriangleAlert } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/shared/ui/alert";
import { Badge } from "@/shared/ui/badge";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/shared/ui/breadcrumb";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/shared/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/shared/ui/collapsible";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/shared/ui/empty";
import { Input } from "@/shared/ui/input";
import { Kbd } from "@/shared/ui/kbd";
import { Separator } from "@/shared/ui/separator";
import { Skeleton } from "@/shared/ui/skeleton";
import { Spinner } from "@/shared/ui/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/shared/ui/tooltip";
import { Section, Specimen } from "./section";

const BUTTONS = ["default", "secondary", "outline", "ghost", "link", "destructive"] as const;
const BADGES = ["default", "secondary", "outline", "destructive", "ghost"] as const;

/** Each shadcn component of src/shared/ui once, with its variants. */
export function Parts() {
  return (
    <Section
      id="components"
      title="Kit components"
      note="The shadcn files in src/shared/ui, as the CLI wrote them. Pages compose these and utilities; nothing here has a stylesheet."
    >
      <Specimen label="Button: variants">
        {BUTTONS.map((v) => (
          <Button key={v} variant={v}>
            {v}
          </Button>
        ))}
      </Specimen>
      <Specimen label="Button: sizes and states">
        <Button size="sm">small</Button>
        <Button>default</Button>
        <Button size="lg">large</Button>
        <Button size="icon" variant="outline" aria-label="Search">
          <Search />
        </Button>
        <Button disabled>disabled</Button>
      </Specimen>
      <Specimen label="Input, Kbd, Spinner, Tooltip">
        <Input aria-label="Sample input" placeholder="Search the vault" className="w-60" />
        <Input aria-label="Disabled input" disabled value="disabled" className="w-40" readOnly />
        <Kbd>/</Kbd>
        <Spinner aria-label="Loading" />
        <Tooltip>
          <TooltipTrigger asChild>
            <Button variant="outline">Hover or focus me</Button>
          </TooltipTrigger>
          <TooltipContent>A tooltip</TooltipContent>
        </Tooltip>
      </Specimen>
      <Specimen label="Badge">
        {BADGES.map((v) => (
          <Badge key={v} variant={v}>
            {v}
          </Badge>
        ))}
      </Specimen>
      <Specimen label="Card" className="grid gap-4 sm:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Card title</CardTitle>
            <CardDescription>A description, in the muted ink.</CardDescription>
          </CardHeader>
          <CardContent>Content sits under the header.</CardContent>
        </Card>
        <Alert>
          <Inbox />
          <AlertTitle>Alert</AlertTitle>
          <AlertDescription>The default variant, with an icon.</AlertDescription>
        </Alert>
        <Alert variant="destructive">
          <TriangleAlert />
          <AlertTitle>Alert, destructive</AlertTitle>
          <AlertDescription>What failed and what to do next.</AlertDescription>
        </Alert>
        <Empty className="border">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <Inbox />
            </EmptyMedia>
            <EmptyTitle>Empty</EmptyTitle>
            <EmptyDescription>Nothing here yet.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      </Specimen>
      <Specimen label="Table" className="rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Title</TableHead>
              <TableHead className="text-right">Written</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow>
              <TableCell>Renewal plan</TableCell>
              <TableCell className="text-right tabular-nums">7 Dec 2026</TableCell>
            </TableRow>
            <TableRow>
              <TableCell>Pilot checklist</TableCell>
              <TableCell className="text-right tabular-nums">3 Dec 2026</TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </Specimen>
      <Specimen label="Tabs, Breadcrumb, Separator, Skeleton, Collapsible" className="grid gap-4">
        <Tabs defaultValue="all">
          <TabsList>
            <TabsTrigger value="all">All</TabsTrigger>
            <TabsTrigger value="recent">Recent</TabsTrigger>
          </TabsList>
          <TabsContent value="all" className="text-soft text-sm">
            The first tab.
          </TabsContent>
          <TabsContent value="recent">The second tab.</TabsContent>
        </Tabs>
        <Breadcrumb>
          <BreadcrumbList>
            <BreadcrumbItem>Overview</BreadcrumbItem>
            <BreadcrumbSeparator />
            <BreadcrumbItem>kind-a</BreadcrumbItem>
            <BreadcrumbSeparator />
            <BreadcrumbPage>Robin Vale</BreadcrumbPage>
          </BreadcrumbList>
        </Breadcrumb>
        <Separator />
        <div className="grid gap-2">
          <Skeleton className="h-5 w-2/5" />
          <Skeleton className="h-3 w-full" />
        </div>
        <Collapsible defaultOpen>
          <CollapsibleTrigger asChild>
            <Button variant="link" className="h-auto p-0">
              2 empty kinds
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent className="mt-2 text-soft text-sm">kind-b, kind-c</CollapsibleContent>
        </Collapsible>
      </Specimen>
    </Section>
  );
}
