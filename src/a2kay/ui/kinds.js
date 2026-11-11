// How a kind looks everywhere it is named (ADR 0078): one icon and one colour, so a kind reads as a kind in the
// sidebar, on a chip and in a list. A kind nobody styled gets a quiet default. `tone` names a `.tone-*` class.

const STYLES = {
  conversation: { icon: "💬", tone: "sky" },
  record: { icon: "🎙️", tone: "sky" },
  speaker: { icon: "🗣️", tone: "sky" },
  inbox: { icon: "📥", tone: "sky" },
  person: { icon: "👤", tone: "violet" },
  org: { icon: "🏢", tone: "violet" },
  project: { icon: "🗂️", tone: "emerald" },
  research: { icon: "🔬", tone: "emerald" },
  experiment: { icon: "🧪", tone: "emerald" },
  task: { icon: "☑️", tone: "amber" },
  action_item: { icon: "✅", tone: "amber" },
  list: { icon: "📋", tone: "amber" },
  list_item: { icon: "▫️", tone: "amber" },
  decision: { icon: "⚖️", tone: "rose" },
  question: { icon: "❓", tone: "rose" },
  ask: { icon: "🙋", tone: "rose" },
  option: { icon: "🔀", tone: "rose" },
  doc: { icon: "📄", tone: "slate" },
  note: { icon: "📝", tone: "slate" },
  journal: { icon: "📓", tone: "slate" },
  source: { icon: "🔗", tone: "slate" },
  excerpt: { icon: "✂️", tone: "slate" },
  observation: { icon: "👁️", tone: "slate" },
  assessment: { icon: "📊", tone: "slate" },
};

/** The icon and tone of a kind (a plugin's `plugin.kind` is styled by its kind). */
export const kindStyle = (kind) => STYLES[String(kind).split(".").pop()] || { icon: "▫️", tone: "slate" };
