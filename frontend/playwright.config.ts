import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

const backend = fileURLToPath(new URL("../backend/", import.meta.url));
const virtualenvPython = process.platform === "win32" ? ".\\.venv\\Scripts\\python.exe" : "./.venv/bin/python";
const python = existsSync(join(backend, virtualenvPython)) ? virtualenvPython : "python";
const port = "18420";
const baseURL = `http://127.0.0.1:${port}`;
const dashboardToken = "fixture-browser-unlock";
const workspace = mkdtempSync(join(tmpdir(), "cinesniper-e2e-"));

process.once("exit", () => rmSync(workspace, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }));

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  forbidOnly: !!process.env.CI,
  metadata: { dashboardToken },
  use: { ...devices["Desktop Chrome"], baseURL },
  webServer: {
    command: `"${python}" -m app.main`,
    cwd: backend,
    url: `${baseURL}/api/health`,
    reuseExistingServer: false,
    env: {
      CINESNIPER_HOST: "127.0.0.1",
      CINESNIPER_PORT: port,
      CINESNIPER_API_TOKEN: dashboardToken,
      CINESNIPER_PROVIDER: "dry_run",
      CINESNIPER_TIMEZONE: "Asia/Dhaka",
      CINESNIPER_DB_PATH: join(workspace, "cinesniper.db"),
      CINESNIPER_LOG_DIR: join(workspace, "logs"),
      CINESNIPER_AUTO_START_MONITOR: "false",
      CINESNIPER_ALLOW_LIVE_PURCHASES: "false",
      CINESNIPER_DESKTOP_NOTIFICATIONS: "false",
      CINESNIPER_TELEGRAM_BOT_TOKEN: "",
      CINESNIPER_TELEGRAM_ALLOWED_USER_IDS: "",
      PYTHON_KEYRING_BACKEND: "keyring.backends.null.Keyring",
    },
  },
});
