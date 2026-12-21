import { Suspense, lazy } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { StatsSummary, StatsTimeline, TopSpendersResponse } from "@/api/types";
import { useDataSource } from "@/hooks/useDataSource";
import { authorHref, personHref } from "@/lib/labels";
import { formatCurrencyFull, formatNumber, formatDate, partyUf } from "@/utils/format";
import { Avatar } from "@/components/ds/Avatar";
import { DataProfileNote } from "@/components/ds/DataProfileNote";
import { PageHeader } from "@/components/ds/PageHeader";
import { StatTile } from "@/components/ds/StatTile";
import { Section } from "@/components/ds/Section";
import { Money } from "@/components/ds/Money";
import { BarList } from "@/components/ds/BarList";
import { QueryState } from "@/components/ds/QueryState";

const MacroTimelineChart = lazy(() =>
  import("@/components/dashboard/MacroTimelineChart").then((m) => ({ default: m.MacroTimelineChart })),
);

export function Dashboard() {
  const { ready, source, profile } = useDataSource();
  const v2 = source === "v2";
  const statsQuery = useQuery<StatsSummary>({
    queryKey: ["stats"],
    queryFn: () => api.stats.summary(),
    staleTime: 60_000,
  });

  const timelineQuery = useQuery<StatsTimeline>({
    queryKey: ["stats-timeline"],
    queryFn: () => api.stats.timeline(),
    staleTime: 60_000,
  });

  const topQuery = useQuery<TopSpendersResponse>({
    queryKey: ["topSpenders", 10],
    queryFn: () => api.graph.topSpenders({ limit: 10 }),
    staleTime: 60_000,
  });

  const lastSync = statsQuery.data?.last_sync_at ? new Date(statsQuery.data.last_sync_at) : null;

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      <PageHeader
        label="Painel"
        title="Siga o dinheiro público, nos dois sentidos."
        meta={lastSync ? `Atualizado em ${formatDate(lastSync)}` : undefined}
      />

      <div className="flex flex-col gap-3">
        <p className="text-body">
          Use a busca no topo da tela para encontrar um parlamentar ou uma empresa.
        </p>
        <div className="flex flex-wrap gap-x-6 gap-y-1 text-body">
          <Link to="/people" className="inline-flex min-h-11 items-center underline underline-offset-4">Ver todos os parlamentares</Link>
          <Link to="/graph" className="inline-flex min-h-11 items-center underline underline-offset-4">Explorar o grafo</Link>
        </div>
      </div>

      <QueryState query={statsQuery} notFoundTitle="Resumo não encontrado">
        {(stats) => (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {v2 && stats.total_people !== undefined ? (
              <StatTile
                label="Parlamentares"
                value={formatNumber(stats.total_people)}
                note={`${formatNumber(stats.total_deputies)} deputados · ${formatNumber(stats.total_senators ?? 0)} senadores`}
              />
            ) : (
              <StatTile label="Deputados" value={formatNumber(stats.total_deputies)} />
            )}
            <StatTile label="Beneficiários" value={formatNumber(stats.total_beneficiaries)} />
            <StatTile
              label="Total de emendas"
              tone="amendment"
              value={<Money value={stats.total_amendments_brl} />}
              note={stats.latest_amendment_year ? `Até ${stats.latest_amendment_year}` : undefined}
            />
            <StatTile
              label="Cota parlamentar"
              tone="ceap"
              value={<Money value={stats.total_quota_brl ?? stats.total_ceap_brl} />}
              note={
                stats.quota_camara_brl !== undefined && stats.quota_senado_brl !== undefined
                  ? `Câmara ${formatCurrencyFull(stats.quota_camara_brl)} · Senado ${formatCurrencyFull(stats.quota_senado_brl)} (líquido)`
                  : undefined
              }
            />
          </div>
        )}
      </QueryState>
      {ready && <DataProfileNote profile={profile} scope="data" />}

      <QueryState query={timelineQuery} notFoundTitle="Série histórica indisponível" notFoundLevel="section">
        {(timeline) => (
          <Suspense fallback={<div className="h-72 animate-pulse rounded-md bg-rule" aria-hidden="true" />}>
            <MacroTimelineChart timeline={timeline} />
          </Suspense>
        )}
      </QueryState>

      <Section id="top" title="Quem mais enviou emendas">
        <QueryState
          query={topQuery}
          notFoundTitle="Ranking não encontrado"
          notFoundLevel="section"
          isEmpty={(d) => d.items.length === 0}
          emptyMessage="Nenhum parlamentar no ranking."
        >
          {(top) => (
            <BarList
              tone="amendment"
              items={top.items.map((d) => {
                const pu = partyUf(d.party, d.uf ?? d.state);
                return {
                  key: d.graph_id,
                  label: pu ? `${d.name} · ${pu}` : d.name,
                  href: d.node_type === "collective_author" && d.author_id != null ? authorHref(d.author_id) : personHref(d),
                  value: d.total_brl,
                  leading: d.node_type !== "collective_author" ? <Avatar name={d.name} src={d.photo_url} size="sm" decorative /> : undefined,
                };
              })}
            />
          )}
        </QueryState>
      </Section>
    </div>
  );
}
