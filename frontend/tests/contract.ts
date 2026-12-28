import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const root = `${resolve(import.meta.dirname, "../../contract")}/`;
const read = (name: string): unknown => JSON.parse(readFileSync(root + name, "utf8"));

export const kinds = (): string[] => read("kinds.json") as string[];
export const refusals = (): string[] => ["entity_read_withheld"];
export const calls = (): string[] =>
  readdirSync(`${root}samples`)
    .map((f) => f.replace(/\.json$/, ""))
    .filter((c) => !refusals().includes(c));
export const sample = (call: string): unknown => read(`samples/${call}.json`);
