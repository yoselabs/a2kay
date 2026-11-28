// A body's Markdown for the owner's page (ADR 0078 item 6). markdown-it only tokenizes; this turns its tokens into
// a tree of {tag, attrs, kids} and strings, and `toDom` draws that with createElement and text nodes. No HTML string
// is ever built, so a body cannot put markup in the page: raw HTML, and any link that is not http(s), mailto or an
// in-page address, stays visible text.

import MarkdownIt from "./markdown-it.js";

const md = new MarkdownIt({ html: false, linkify: false, typographer: false });
const WIKILINK = /^\[\[([^\]|\n]+)(?:\|([^\]\n]*))?\]\]/;
const ENTITY_REF = /^[a-z_]+\/\S+$/;
const SAFE_HREF = /^(https?:|mailto:|#)/i;
const TASK = /^\[( |x|X)\] /;

// `[[kind/id|name]]` as an inline token. markdown-it has already decided what is code by the time it asks, so a
// link-shaped text in a code span, a fence or an indented block is never offered here.
md.inline.ruler.before("link", "wikilink", (state, silent) => {
  const m = WIKILINK.exec(state.src.slice(state.pos));
  if (!m) return false;
  if (!silent) {
    const token = state.push("wikilink", "", 0);
    token.meta = { target: /** @type {string} */ (m[1]).trim(), name: (m[2] || "").trim(), raw: m[0] };
  }
  state.pos += m[0].length;
  return true;
});

/**
 * @param {string} tag
 * @param {Record<string, string>} attrs
 * @returns {import("./types").MdNode}
 */
const element = (tag, attrs = {}) => ({ tag, attrs, kids: [] });
/**
 * @param {string} href
 * @returns {Record<string, string>}
 */
const external = (href) => ({ href, rel: "noopener noreferrer", target: "_blank" });

// Tokens in, tree out. `stack` holds the open elements; a close token pops. Inline tokens recurse into their children.
/**
 * @param {import("./markdown-it.js").Token[]} tokens
 * @param {import("./types").MdNode[]} stack
 * @param {{ links: string[] }} state
 */
function build(tokens, stack, state) {
  const top = () => /** @type {import("./types").MdNode} */ (stack[stack.length - 1]);
  for (const token of tokens) {
    switch (token.type) {
      case "inline":
        build(token.children || [], stack, state);
        break;
      case "text":
        top().kids.push(token.content);
        break;
      case "softbreak":
        top().kids.push("\n");
        break;
      case "hardbreak":
        top().kids.push(element("br"));
        break;
      case "code_inline": {
        const node = element("code");
        node.kids.push(token.content);
        top().kids.push(node);
        break;
      }
      case "fence":
      case "code_block": {
        const code = element("code");
        code.kids.push(token.content);
        const pre = element("pre");
        pre.kids.push(code);
        top().kids.push(pre);
        break;
      }
      case "hr":
        top().kids.push(element("hr"));
        break;
      case "wikilink": {
        const { target, name, raw } = token.meta;
        if (!ENTITY_REF.test(target)) {
          top().kids.push(raw);
          break;
        }
        const node = element("a", { href: `#/e/${target}` });
        node.kids.push(name || target);
        top().kids.push(node);
        break;
      }
      case "image": {
        const href = token.attrGet("src") || "";
        const label = token.content || href;
        if (!SAFE_HREF.test(href)) {
          top().kids.push(label);
          break;
        }
        const node = element("a", external(href));
        node.kids.push(label);
        top().kids.push(node);
        break;
      }
      case "link_open": {
        const href = token.attrGet("href") || "";
        state.links.push(href);
        if (SAFE_HREF.test(href)) {
          const node = element("a", external(href));
          top().kids.push(node);
          stack.push(node);
        }
        break;
      }
      case "link_close": {
        const href = state.links.pop();
        if (SAFE_HREF.test(/** @type {string} */ (href))) stack.pop();
        else top().kids.push(` (${href})`); // the label was written inline; the address stays visible
        break;
      }
      default:
        if (token.nesting === 1 && !token.hidden) {
          const node = element(token.tag);
          if (token.type === "ordered_list_open" && token.attrGet("start")) node.attrs.start = /** @type {string} */ (token.attrGet("start"));
          top().kids.push(node);
          stack.push(node);
        } else if (token.nesting === -1 && !token.hidden) {
          stack.pop();
        }
    }
  }
}

// `- [ ] text` is a task: a disabled checkbox, then the text.
/**
 * @param {import("./types").MdNode | string} node
 */
function markTasks(node) {
  if (typeof node === "string") return;
  node.kids.forEach(markTasks);
  if (node.tag !== "li" || typeof node.kids[0] !== "string") return;
  const m = TASK.exec(node.kids[0]);
  if (!m) return;
  const box = element("input", { type: "checkbox", disabled: "" });
  if (m[1] !== " ") box.attrs.checked = "";
  node.kids.splice(0, 1, box, node.kids[0].slice(m[0].length));
}

// A table row splits at every `|`, even the one inside `[[kind/id|name]]`, which would cut the link in two cells. Escaping
// that pipe on a table row keeps the link whole (markdown-it takes `\|` back to `|` inside the cell).
const NAMED_LINK = /\[\[[^\]|\n]+\|[^\]\n]*\]\]/g;
/**
 * @param {string} text
 * @returns {string}
 */
const keepLinksWhole = (text) =>
  text.split("\n").map((line) => (line.trimStart().startsWith("|") ? line.replace(NAMED_LINK, (m) => m.replace("|", "\\|")) : line)).join("\n");

/**
 * Markdown text to the list of top-level nodes: strings and `{tag, attrs, kids}`.
 *
 * @param {string | null | undefined} text
 * @returns {(import("./types").MdNode | string)[]}
 */
export function tree(text) {
  const root = element("div");
  build(md.parse(keepLinksWhole(text || ""), {}), [root], { links: [] });
  root.kids.forEach(markTasks);
  return root.kids;
}

/**
 * @param {import("./types").MdNode | string} node
 * @returns {Node}
 */
function draw(node) {
  if (typeof node === "string") return document.createTextNode(node);
  const out = document.createElement(node.tag);
  for (const [name, value] of Object.entries(node.attrs || {})) out.setAttribute(name, value);
  for (const kid of node.kids || []) out.append(draw(kid));
  return out;
}

/**
 * Markdown text to a DOM fragment, built from text nodes and elements only.
 *
 * @param {string | null | undefined} text
 * @returns {DocumentFragment}
 */
export function toDom(text) {
  const out = document.createDocumentFragment();
  for (const node of tree(text)) out.append(draw(node));
  return out;
}
