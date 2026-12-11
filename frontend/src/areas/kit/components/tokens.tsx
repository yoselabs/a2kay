import { cn } from "@/shared/lib/utils";
import { Section, Specimen } from "./section";

const COLOURS = [
  ["background", "bg-background text-foreground"],
  ["card", "bg-card text-card-foreground"],
  ["muted", "bg-muted text-foreground"],
  ["sheet", "bg-sheet text-foreground"],
  ["rule", "bg-rule text-foreground"],
  ["border", "bg-border text-foreground"],
  ["foreground", "bg-foreground text-background"],
  ["soft", "bg-soft text-background"],
  ["muted-foreground", "bg-muted-foreground text-background"],
  ["primary", "bg-primary text-primary-foreground"],
  ["accent", "bg-accent text-accent-foreground"],
  ["destructive", "bg-destructive text-background"],
  ["navy", "bg-navy text-on-navy"],
  ["navy-ink", "bg-navy-ink text-background"],
  ["ok", "bg-ok text-background"],
  ["warn", "bg-warn text-background"],
  ["idle", "bg-idle text-background"],
] as const;

const RADII = ["rounded-sm", "rounded-md", "rounded-lg", "rounded-xl", "rounded-bar", "rounded-tile"];
const SHADOWS = [
  ["shadow-clay", "tile"],
  ["shadow-clay-s", "card"],
  ["shadow-clay-ink", "nav mark"],
  ["shadow-float", "nav bar"],
  ["shadow-press", "well"],
  ["shadow-press-s", "tag"],
  ["shadow-paper", "sheet"],
] as const;
const TYPE = [
  ["font-bold font-serif text-4xl tracking-tight", "Page title"],
  ["font-bold font-serif text-xl", "Section title"],
  ["font-serif text-[17px] leading-[1.72]", "Reading text, set in the serif"],
  ["text-sm", "Interface text, 14 px"],
  ["font-semibold text-sm", "Interface text, strong"],
  ["text-muted-foreground text-xs", "Meta, 12 px"],
  ["font-bold text-muted-foreground text-xs uppercase tracking-widest", "Caption"],
  ["font-mono text-sm", "kind-a/robin-vale"],
] as const;

/** Every colour token in a panel pinned to one theme, so both themes sit on the page at once. */
function Palette({ theme }: { theme: "light" | "dark" }) {
  return (
    <div data-slot="palette" className={cn(theme, "rounded-tile bg-background p-4 text-foreground")}>
      <p className="mb-3 font-semibold text-sm">{theme}</p>
      <ul className="grid grid-cols-3 gap-2.5">
        {COLOURS.map(([name, look]) => (
          <li key={name} className="overflow-hidden rounded-lg border bg-card">
            <div className={cn("flex h-11 items-end p-2 font-bold text-xs", look)}>Aa</div>
            <p className="truncate px-2 py-1.5 font-mono text-[11px]">{name}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The theme's tokens: colour in both themes, radius, depth and type. `theme.css` is where they are defined. */
export function Tokens() {
  return (
    <Section
      id="tokens"
      title="Theme tokens"
      note="Harbor's values under shadcn's names, defined once in theme.css: surfaces mist, what acts bronze, structure navy. Every colour is a token, never a raw value."
    >
      <div className="grid gap-4 lg:grid-cols-2">
        <Palette theme="light" />
        <Palette theme="dark" />
      </div>
      <Specimen label="Radius">
        {RADII.map((r) => (
          <div key={r} className={cn(r, "grid size-16 place-items-center bg-muted font-mono text-[11px] shadow-press")}>
            {r.slice(8)}
          </div>
        ))}
      </Specimen>
      <Specimen label="Depth" className="grid grid-cols-4 gap-4 sm:grid-cols-7">
        {SHADOWS.map(([s, use]) => (
          <div
            key={s}
            className={cn(
              s,
              "grid h-16 place-items-center rounded-lg text-center text-xs",
              s === "shadow-clay-ink" ? "bg-navy text-on-navy" : "bg-card",
            )}
          >
            {use}
          </div>
        ))}
      </Specimen>
      <Specimen label="Type" className="grid gap-2">
        {TYPE.map(([look, sample]) => (
          <p key={look} className={look}>
            {sample}
          </p>
        ))}
      </Specimen>
    </Section>
  );
}
