// Types for the vendored markdown-it.js (14.1.0): only the surface markdown.js uses. The bundle itself is not type-checked.
export interface Token {
  type: string;
  tag: string;
  nesting: number;
  hidden: boolean;
  content: string;
  children: Token[] | null;
  meta: any;
  attrGet(name: string): string | null;
}
export interface StateInline {
  src: string;
  pos: number;
  push(type: string, tag: string, nesting: number): Token;
}
export default class MarkdownIt {
  constructor(options?: { html?: boolean; linkify?: boolean; typographer?: boolean });
  inline: {
    ruler: { before(beforeName: string, ruleName: string, fn: (state: StateInline, silent: boolean) => boolean): void };
  };
  parse(src: string, env: object): Token[];
}
