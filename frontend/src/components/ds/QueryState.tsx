import type { ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { ApiError } from "@/api/client";
import { NotFoundState } from "@/components/ds/NotFoundState";

function Skeleton() {
  return (
    <div role="status" aria-busy="true" aria-label="Carregando" className="flex flex-col gap-3">
      <div className="h-8 w-2/3 animate-pulse rounded-md bg-rule" />
      <div className="h-24 animate-pulse rounded-md bg-rule" />
    </div>
  );
}

export function QueryState<T>({ query, notFoundTitle, notFoundLinks, notFoundLevel = "page", isEmpty, emptyMessage, skeleton, children }: {
  query: UseQueryResult<T>;
  notFoundTitle: string;
  notFoundLinks?: ReactNode;
  notFoundLevel?: "page" | "section";
  isEmpty?: (d: T) => boolean;
  emptyMessage?: string;
  skeleton?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (query.isPending) return <>{skeleton ?? <Skeleton />}</>;
  if (query.isError) {
    if (query.error instanceof ApiError && query.error.status === 404) {
      return <NotFoundState title={notFoundTitle} links={notFoundLinks} level={notFoundLevel} />;
    }
    return (
      <div role="alert" className="flex flex-col items-start gap-3 rounded-md border border-danger bg-surface p-4">
        <p className="text-body text-danger">Não foi possível carregar os dados.</p>
        <button
          type="button"
          onClick={() => query.refetch()}
          className="min-h-11 rounded-md border border-ink px-4 text-body font-bold text-ink"
        >
          Tentar novamente
        </button>
      </div>
    );
  }
  if (isEmpty?.(query.data)) {
    return <p className="py-6 text-body text-muted-foreground">{emptyMessage ?? "Nenhum dado disponível."}</p>;
  }
  return <>{children(query.data)}</>;
}
