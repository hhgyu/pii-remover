import { expect, test } from "bun:test";
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { WindowsBackendLog } from "./windows-backend-log.js";

test("restarts append and midnight rotation retains five dated logs only", () => {
  const directory = mkdtempSync(join(tmpdir(), "pii-log-"));
  try {
    writeFileSync(join(directory, "windows-startup.log"), "legacy");
    const log = new WindowsBackendLog(directory);
    for (let day = 1; day <= 6; day++) {
      log.write("stderr", `day ${day}`, new Date(2026, 11, day, 23, 59));
    }
    new WindowsBackendLog(directory).write("launcher", "restarted", new Date(2026, 11, 6, 23, 59));
    expect(readdirSync(directory).sort()).toEqual([
      ...[2, 3, 4, 5, 6].map(day => `windows-backend-2026-12-0${day}.log`),
      "windows-startup.log",
    ]);
    const latest = readFileSync(join(directory, "windows-backend-2026-12-06.log"), "utf8");
    expect(latest).toContain("[stderr] day 6");
    expect(latest).toContain("[launcher] restarted");
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});
