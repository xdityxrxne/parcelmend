import { defineConfig, devices } from "@playwright/test";

// Always run through `docker compose run --rm e2e`, never on the host.
export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  workers: 2,
  forbidOnly: true,
  reporter: [["list"]],
  use: { baseURL: process.env.BASE_URL ?? "http://localhost:3000", trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1360, height: 900 } } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
});
