import { appendFileSync, readdirSync, unlinkSync } from "node:fs";
import { join } from "node:path";

const dailyLog = /^windows-backend-\d{4}-\d{2}-\d{2}\.log$/;

export class WindowsBackendLog {
  private date = "";
  constructor(private readonly directory: string) {}

  write(source: string, message: string, now = new Date()): void {
    const date = [now.getFullYear(), now.getMonth() + 1, now.getDate()]
      .map(value => String(value).padStart(2, "0")).join("-");
    const file = join(this.directory, `windows-backend-${date}.log`);
    appendFileSync(file, `${now.toISOString()} [${source}] ${message}\n`, "utf8");
    if (date === this.date) return;
    this.date = date;
    const old = readdirSync(this.directory).filter(name => dailyLog.test(name)).sort().reverse();
    for (const name of old.slice(5)) unlinkSync(join(this.directory, name));
  }
}
