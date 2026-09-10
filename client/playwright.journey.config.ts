import { defineConfig, devices } from "playwright/test";

export default defineConfig({
  testDir: "./tests/journey",
  timeout: 30_000,
  expect: { timeout: 7_000 },
  workers: 1,
  outputDir: "../tmp/reading-experience/journey-results",
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:5174", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "uv run python -m tests.e2e.reading_app",
      cwd: "../server",
      url: "http://127.0.0.1:8001/health",
      timeout: 30_000,
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5174 --strictPort",
      env: {
        VITE_API_URL: "http://127.0.0.1:8001",
        VITE_SERVER_WS_URL: "http://127.0.0.1:8001",
      },
      url: "http://127.0.0.1:5174",
      reuseExistingServer: false,
    },
  ],
});
