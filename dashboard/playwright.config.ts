import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:4173" },
  webServer: { command: "npm run serve", url: "http://127.0.0.1:4173", reuseExistingServer: false },
});
