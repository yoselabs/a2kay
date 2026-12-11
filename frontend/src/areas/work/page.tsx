import { useOntologyUi } from "@/gen/api/ontology/ontology";
import { Block } from "@/shared/components/block";
import { PageSub, PageTitle, SectionTitle } from "@/shared/components/headings";
import { queueKinds } from "@/shared/lib/queue";
import { AttentionSection, Notice } from "./components/attention";
import { BoardSection } from "./components/board";
import { CountTiles } from "./components/count-tiles";
import { boardKinds } from "./lib/board";
import { useWorkSearch } from "./lib/selection";

/** `/ui/work`: what waits on the owner (the attention list) above the state of the work as lanes (the board). Both come from the ontology's queues and boards; nothing here is writable. */
export function WorkPage() {
  const ontology = useOntologyUi();
  const today = new Date();
  const { sel, kind, select, setKind } = useWorkSearch();
  return (
    <>
      <PageTitle>Work</PageTitle>
      <PageSub>
        <p>Read only. Nothing here can be dragged or filed; changes come from agents and the CLI.</p>
      </PageSub>
      <Block query={ontology} label="Work" lines={6}>
        {(model) => {
          const queues = queueKinds(model.kinds ?? []);
          const boards = boardKinds(model.kinds ?? []);
          const current = boards.find((b) => b.name === kind) ?? boards[0] ?? null;
          return (
            <>
              <CountTiles queues={queues} board={current} today={today} />
              <section id="attention" aria-label="Needs attention" className="scroll-mt-20">
                <SectionTitle note="every queue the ontology declares">Needs attention</SectionTitle>
                <AttentionSection queues={queues} today={today} selected={sel} onSelect={select} />
              </section>
              <section id="board" aria-label="Board" className="scroll-mt-20">
                <SectionTitle note="lanes are the values of the board field, in the order the kind lists them">
                  Board
                </SectionTitle>
                {current ? (
                  <BoardSection
                    boards={boards}
                    current={current}
                    onKind={setKind}
                    today={today}
                    selected={sel}
                    onSelect={select}
                  />
                ) : (
                  <Notice title="No board">
                    No kind has a board. A kind gets one when its ontology sets ui.options.board.
                  </Notice>
                )}
              </section>
            </>
          );
        }}
      </Block>
    </>
  );
}
