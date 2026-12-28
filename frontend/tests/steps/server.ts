import { vi } from "vitest";
import { sample } from "../contract";

export class Server {
  calls: { verb: string; body: unknown; query: Record<string, string> }[] = [];
  private replies = new Map<string, (body: unknown) => unknown>();
  private refusals = new Map<string, string>();
  private hung = new Set<string>();
  private picky: { verb: string; code: string; match: (body: unknown) => boolean }[] = [];

  answer(verb: string, body: unknown): this {
    this.replies.set(verb, () => body);
    return this;
  }

  answerWith(verb: string, reply: (body: unknown) => unknown): this {
    this.replies.set(verb, reply);
    return this;
  }

  refuseOnce(verb: string, code: string): this {
    this.refusals.set(verb, code);
    return this;
  }

  refuseWhen(verb: string, code: string, match: (body: unknown) => boolean): this {
    this.picky.push({ verb, code, match });
    return this;
  }

  hang(verb: string): this {
    this.hung.add(verb);
    return this;
  }

  asked(verb: string): unknown[] {
    return this.calls.filter((c) => c.verb === verb).map((c) => c.body);
  }

  askedQuery(verb: string): Record<string, string>[] {
    return this.calls.filter((c) => c.verb === verb).map((c) => c.query);
  }

  install(): this {
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit): Promise<Response> => {
      const verb = (url.split("?")[0] ?? "").replace("/v1/", "");
      const body: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      this.calls.push({ verb, body, query: Object.fromEntries(new URLSearchParams(url.split("?")[1] ?? "")) });
      if (this.hung.has(verb)) return new Promise<Response>(() => {});
      const refuse = (code: string) => {
        const envelope = { code, message: "The server said no.", hint: "Try again later.", retryable: false };
        return new Response(JSON.stringify(envelope), { status: code === "vault_locked" ? 503 : 400 });
      };
      const at = this.picky.findIndex((p) => p.verb === verb && p.match(body));
      if (at >= 0) return refuse((this.picky.splice(at, 1)[0] as { code: string }).code);
      const code = this.refusals.get(verb);
      if (code) {
        this.refusals.delete(verb);
        return refuse(code);
      }
      const reply = this.replies.get(verb);
      const out = reply ? reply(body) : sample(verb);
      return new Response(JSON.stringify(out));
    });
    return this;
  }
}
