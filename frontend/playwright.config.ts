import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  retries: 0,
  timeout: 60000,
  reporter: "list",
  use: {
    baseURL: process.env.M5_ORIGIN,
    browserName: "chromium",
    trace: "off",
    video: "off",
    viewport: { width: 1440, height: 1024 },
  },
});
