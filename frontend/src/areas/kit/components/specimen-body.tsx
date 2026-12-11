import { Anchor } from "@/shared/components/link";
import { Markdown } from "@/shared/components/markdown";
import { Sheet } from "@/shared/components/tile";
import { Section } from "./section";

const BODY = `The renewal moves to the new schedule. Owner: [[kind-a/robin-vale|Robin Vale]], with [[kind-b/fabrikam-pilot]] as the first wave.

## What changes

- One manifest for every site
- A **late truck** changes one line, not five
- Read the [Acme page](https://example.com/acme) first

> Open question: does the pilot wait for the full manifest?

1. Freeze scope
2. Run the dry run

| Site | Wave |
|:-----|-----:|
| North | 1 |
| South | 2 |

Raw markup stays text: <b>not bold</b> and <script>alert(1)</script>. A [script link](javascript:alert(1)) is only its words, and [run the script](data:text/html;base64,AAAA) too.

\`\`\`
plain code, kept exactly
\`\`\`
`;

/** The Markdown body on a reading sheet: raw HTML stays characters, a link keeps only a safe scheme, a wikilink is a link. */
export function BodySpecimen() {
  return (
    <Section
      id="markdown"
      title="Markdown body"
      note="The body is drawn as text nodes, element by element, with no prose stylesheet."
    >
      <Sheet className="max-w-3xl font-serif text-[17px] leading-[1.72]">
        <Markdown
          body={BODY}
          wikilink={(link) => <Anchor href={`/ui/e/${link.target}`}>{link.alias ?? link.target}</Anchor>}
        />
      </Sheet>
    </Section>
  );
}
