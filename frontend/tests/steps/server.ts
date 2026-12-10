// The server as the UI's scenarios see it: `fetch` answers from `contract/samples`, per verb, with per-scenario variations.
// Nothing here is a network: the owner API is faked at the boundary the app itself calls.
import { vi } from "vitest";
import { sample } from "../contract";

export class Server {
  /** Every call the page made: the verb and the body it sent (`undefined` for a GET). */
  calls: { verb: string; body: unknown }[] = [];
  private replies = new Map<string, (body: unknown) => unknown>();
  private refusals = new Map<string, string>();
  private hung = new Set<string>();

  /** Answer `verb` with `body` instead of its contract sample. */
  answer(verb: string, body: unknown): this {
    this.replies.set(verb, () => body);
    return this;
  }

  /** Answer `verb` with what `reply` makes of the request body (a verb that honours its `limit`). */
  answerWith(verb: string, reply: (body: unknown) => unknown): this {
    this.replies.set(verb, reply);
    return this;
  }

  /** Refuse the next call of `verb` with the typed error `code`; the calls after it are answered. */
  refuseOnce(verb: string, code: string): this {
    this.refusals.set(verb, code);
    return this;
  }

  /** Never answer `verb`: the page waits. */
  hang(verb: string): this {
    this.hung.add(verb);
    return this;
  }

  asked(verb: string): unknown[] {
    return this.calls.filter((c) => c.verb === verb).map((c) => c.body);
  }

  install(): this {
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit): Promise<Response> => {
      const verb = (url.split("?")[0] ?? "").replace("/v1/", "");
      const body: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      this.calls.push({ verb, body });
      if (this.hung.has(verb)) return new Promise<Response>(() => {});
      const code = this.refusals.get(verb);
      if (code) {
        this.refusals.delete(verb);
        const envelope = { code, message: "The server said no.", hint: "Try again later.", retryable: false };
        return new Response(JSON.stringify(envelope), { status: code === "vault_locked" ? 503 : 400 });
      }
      const reply = this.replies.get(verb);
      const out = reply ? reply(body) : sample(verb);
      return new Response(JSON.stringify(out));
    });
    return this;
  }
}
