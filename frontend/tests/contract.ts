// The backend's side of the contract as the UI's tests read it: the committed `contract/` folder (ADR 0093), never the Python
// source or a running server.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../contract/", import.meta.url));
const read = (name: string): unknown => JSON.parse(readFileSync(root + name, "utf8"));

export const kinds = (): string[] => read("kinds.json") as string[];
