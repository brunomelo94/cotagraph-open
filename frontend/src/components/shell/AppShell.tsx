import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { Footer } from "./Footer";
import { useDataSource } from "@/hooks/useDataSource";
import { TopBar, navItems } from "./TopBar";

function lastGraphUrl(): string {
  try {
    return localStorage.getItem("lastGraphUrl") ?? "/graph";
  } catch {
    return "/graph";
  }
}

export function AppShell({ children }: { children: ReactNode }) {
  const { state } = useLocation();
  const { ready, source } = useDataSource();
  const ctx = state as { fromGraph?: string; graphUrl?: string } | null;
  return (
    <div className="flex min-h-screen flex-col bg-ground">
      <a href="#conteudo" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:bg-surface focus:px-3 focus:py-2 focus:text-ink">
        Pular para o conteúdo
      </a>
      <TopBar items={navItems(lastGraphUrl(), ready && source === "legacy")} />
      {ctx?.fromGraph && ctx.graphUrl && (
        <div className="mx-auto w-full max-w-6xl px-4 pt-4 sm:px-6">
          <Link to={ctx.graphUrl} className="text-label text-amendment">
            ← Voltar ao grafo
          </Link>
        </div>
      )}
      <main id="conteudo" tabIndex={-1} className="flex-1">
        {children}
      </main>
      <Footer />
    </div>
  );
}
