import { spawn } from "node:child_process";
import { closeSync, openSync, readdirSync, unlinkSync } from "node:fs";
import { createInterface } from "node:readline";
import { join } from "node:path";
import { WindowsBackendLog } from "./windows-backend-log.js";

const [directory, script, ...args] = process.argv.slice(2);
if (!directory || !script) throw new Error("Missing Windows backend launcher arguments");
const log = new WindowsBackendLog(directory);
for (const name of readdirSync(directory)) {
  const match = /^windows-backend-running-(\d+)$/.exec(name);
  if (!match?.[1]) continue;
  try {
    process.kill(Number(match[1]), 0);
  } catch (error) {
    if (!(error instanceof Error) || !("code" in error) || error.code !== "ESRCH") continue;
    log.write("launcher", `previous launcher pid=${match[1]} has no recorded exit`);
    unlinkSync(join(directory, name));
  }
}
const marker = join(directory, `windows-backend-running-${process.pid}`);
closeSync(openSync(marker, "w"));
log.write("launcher", `started pid=${process.pid}`);
const child = spawn(process.execPath, [script, ...args], {
  stdio: ["ignore", "pipe", "pipe"], windowsHide: true,
});
for (const [source, stream] of [["stdout", child.stdout], ["stderr", child.stderr]] as const) {
  createInterface({ input: stream }).on("line", line => log.write(source, line));
}
child.on("error", error => log.write("launcher", `spawn failed: ${error.message}`));
child.on("close", (code, signal) => {
  log.write("launcher", `stopped pid=${process.pid} exit=${code ?? "unknown"} signal=${signal ?? "none"}`);
  unlinkSync(marker);
  process.exitCode = code ?? 1;
});
