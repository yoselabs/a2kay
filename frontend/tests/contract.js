// The backend's side of the contract as the UI's tests read it: one real reply per call (contract/samples/<call>.json, taken
// over a throwaway fictional vault) and the shipped kind names (contract/kinds.json). The UI's tests read the committed
// contract, never the Python source or a running server.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../contract/", import.meta.url));
const read = (name) => JSON.parse(readFileSync(root + name, "utf8"));

export const sample = (call) => read(`samples/${call}.json`);
export const kinds = () => read("kinds.json");
export const openapi = () => read("openapi.json");
