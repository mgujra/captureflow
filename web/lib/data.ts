import fs from "fs";
import path from "path";
import { Snapshot } from "./types";

// server-only: reads the committed snapshot. Re-export client-safe types/constants for convenience.
export * from "./types";

export function getSnapshot(): Snapshot {
  const p = path.join(process.cwd(), "data", "snapshot.json");
  return JSON.parse(fs.readFileSync(p, "utf8")) as Snapshot;
}
