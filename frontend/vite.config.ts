import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath } from "url";

export default defineConfig(({ mode }) => {
  const repoRoot = fileURLToPath(new URL("..", import.meta.url));
  const env = loadEnv(mode, repoRoot, "");
  const backendPort = process.env.BACKEND_PORT ?? env.BACKEND_PORT ?? "8000";

  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
      },
    },
    server: {
      port: 3000,
      allowedHosts: ["host.docker.internal", ".ts.net"],
      proxy: {
        "/api": `http://localhost:${backendPort}`,
        "/health": `http://localhost:${backendPort}`,
      },
    },
  };
});
