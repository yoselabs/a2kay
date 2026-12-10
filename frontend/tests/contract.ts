// The backend's side of the contract as the UI's tests read it: the committed `contract/` folder (ADR 0093), never the Python
// source or a running server.
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const root = `${resolve(import.meta.dirname, "../../contract")}/`;
const read = (name: string): unknown => JSON.parse(readFileSync(root + name, "utf8"));

export const kinds = (): string[] => read("kinds.json") as string[];
/** The calls the contract holds a real reply for. */
export const calls = (): string[] => readdirSync(`${root}samples`).map((f) => f.replace(/\.json$/, ""));
export const sample = (call: string): unknown => read(`samples/${call}.json`);
