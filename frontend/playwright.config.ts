import { defineConfig } from "@playwright/test";

const viewports = {
  phone: { width: 360, height: 780 },
  tablet: { width: 768, height: 1024 },
  desktop: { width: 1280, height: 900 },
} as const;
const schemes = ["light", "dark"] as const;

// E2E_PORT lets parallel git worktrees each test their own dev server.
const port = Number(process.env.E2E_PORT ?? 3000);

export default defineConfig({
  testDir: "./tests",
  use: { baseURL: process.env.BASE_URL ?? `http://localhost:${port}` },
  webServer: {
    command: `npm run dev -- --port ${port} --strictPort`,
    url: process.env.BASE_URL ?? `http://localhost:${port}`,
    reuseExistingServer: true,
    timeout: 60_000,
  },
  projects: [
    { name: "unit", testDir: "./tests/unit" },
    { name: "missions", testMatch: "missions.spec.ts", use: { viewport: viewports.desktop } },
    ...schemes.flatMap((scheme) =>
      Object.entries(viewports).map(([size, viewport]) => ({
        name: `gates-${size}-${scheme}`,
        testDir: "./tests/gates",
        use: { viewport, colorScheme: scheme },
      }))
    ),
    ...schemes.map((scheme) => ({
      name: `visual-${scheme}`,
      testDir: "./tests/visual",
      use: { viewport: viewports.desktop, colorScheme: scheme },
    })),
  ],
});
