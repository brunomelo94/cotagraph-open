import { test, expect } from "@playwright/test";
import { createServer, ViteDevServer } from "vite";
import http from "node:http";

test.describe("dev server allowedHosts", () => {
  let server: ViteDevServer;
  let port: number;

  test.beforeAll(async () => {
    // Start Vite on an ephemeral port using the repository's real vite.config.ts
    // with __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS explicitly unset.
    delete process.env.__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS;
    server = await createServer({
      configFile: "./vite.config.ts",
      optimizeDeps: { noDiscovery: true },
      // Bind to 127.0.0.1 explicitly: on CI runners "localhost" can resolve to ::1 only.
      server: { host: "127.0.0.1", port: 0 },
    });
    const instance = await server.listen();
    const address = instance.httpServer?.address();
    if (!address || typeof address === "string") {
      throw new Error("Failed to get server port");
    }
    port = address.port;
  });

  test.afterAll(async () => {
    if (server) {
      await server.close();
    }
  });

  const requestWithHost = (host: string): Promise<{ status?: number; body: string }> => {
    return new Promise((resolve, reject) => {
      const req = http.request(
        {
          hostname: "127.0.0.1",
          port,
          path: "/",
          headers: { Host: host },
        },
        (res) => {
          let body = "";
          res.on("data", (chunk) => (body += chunk));
          res.on("end", () => resolve({ status: res.statusCode, body }));
        }
      );
      req.on("error", reject);
      req.end();
    });
  };

  test("allows requests with .ts.net hostnames without environment variable", async () => {
    const res = await requestWithHost("my-laptop.ts.net");
    expect(res.status).toBe(200);
    expect(res.body).toContain("<!doctype html>");
  });

  test("allows requests with nested .ts.net subdomain and port in Host header", async () => {
    const res = await requestWithHost(`owner-pc.tailnet-xyz.ts.net:${port}`);
    expect(res.status).toBe(200);
    expect(res.body).toContain("<!doctype html>");
  });

  test("allows requests with exact ts.net apex host", async () => {
    const res = await requestWithHost("ts.net");
    expect(res.status).toBe(200);
    expect(res.body).toContain("<!doctype html>");
  });

  test("preserves access for host.docker.internal and localhost", async () => {
    const dockerRes = await requestWithHost("host.docker.internal");
    expect(dockerRes.status).toBe(200);
    expect(dockerRes.body).toContain("<!doctype html>");

    const localhostRes = await requestWithHost("localhost");
    expect(localhostRes.status).toBe(200);
    expect(localhostRes.body).toContain("<!doctype html>");
  });

  test("rejects untrusted hostnames with 403 Forbidden", async () => {
    const evilRes = await requestWithHost("evil.com");
    expect(evilRes.status).toBe(403);
    expect(evilRes.body).toContain('Blocked request. This host ("evil.com") is not allowed.');

    const nottsRes = await requestWithHost("notts.net");
    expect(nottsRes.status).toBe(403);
    expect(nottsRes.body).toContain('Blocked request. This host ("notts.net") is not allowed.');

    const subEvilRes = await requestWithHost("ts.net.attacker.com");
    expect(subEvilRes.status).toBe(403);
    expect(subEvilRes.body).toContain('Blocked request. This host ("ts.net.attacker.com") is not allowed.');
  });
});
