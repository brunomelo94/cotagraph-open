import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { PeerDistribution, PeerMetric, PeerPeriod } from "@/api/types";
import { Avatar } from "@/components/ds/Avatar";
import { ChartCard } from "@/components/ds/ChartCard";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { Money } from "@/components/ds/Money";
import { QueryState } from "@/components/ds/QueryState";
import { houseLabel } from "@/lib/labels";
import {
  PEER_METRIC_LABELS,
  PEER_PERIOD_LABELS,
  buildBeeswarmLayout,
  buildPeerBenchmarkRows,
  formatPeerSummaryCopy,
  type BeeswarmDot,
  type PeerBenchmarkRow,
} from "@/lib/peerDistribution";
import { cn } from "@/lib/utils";
import { formatCurrency, partyUf } from "@/utils/format";

const SVG_W = 640;
const SVG_H = 190;

const benchmarkColumns: Column<PeerBenchmarkRow>[] = [
  { id: "label", header: "Referência", kind: "text", value: (r) => r.label },
  { id: "value", header: "Valor (líquido)", kind: "money", value: (r) => r.valueBrl },
  { id: "note", header: "Descrição", kind: "text", value: (r) => r.note },
];

function PeerDistributionBody({
  dist,
  photoUrl,
  metric,
  period,
  onMetricChange,
  onPeriodChange,
}: {
  dist: PeerDistribution;
  photoUrl: string | null;
  metric: PeerMetric;
  period: PeerPeriod;
  onMetricChange: (next: PeerMetric) => void;
  onPeriodChange: (next: PeerPeriod) => void;
}) {
  const [selectedPeer, setSelectedPeer] = useState<BeeswarmDot | null>(null);

  const layout = useMemo(
    () => buildBeeswarmLayout(dist, { width: SVG_W, height: SVG_H }),
    [dist],
  );
  const benchmarkRows = useMemo(() => buildPeerBenchmarkRows(dist), [dist]);
  const summaryCopy = useMemo(() => formatPeerSummaryCopy(dist), [dist]);

  const highlightColor = metric === "quota" ? "var(--chart-2)" : "var(--chart-1)";
  const highlightBgClass = metric === "quota" ? "bg-chart-2" : "bg-chart-1";
  const houseName = houseLabel(dist.house);

  const iqrLeft = Math.min(layout.xP25, layout.xP75);
  const iqrWidth = Math.max(2, Math.abs(layout.xP75 - layout.xP25));

  return (
    <div data-testid="peer-beeswarm-card">
      <ChartCard
        title={`Comparação com pares · ${houseName}`}
        sources={
          <div className="flex flex-col gap-1">
            <p>
              Fontes: Portal da Transparência / CGU (emendas), Câmara dos Deputados (CEAP) e Senado Federal (CEAPS).
            </p>
            <p>
              Comparação restrita a parlamentares da mesma Casa ({houseName}). Autores coletivos e códigos pendentes de identificação não entram no conjunto.
            </p>
          </div>
        }
        table={
          <DataTable
            caption={`Resumo estatístico dos pares em ${houseName}`}
            rowKey={(r) => r.id}
            rows={benchmarkRows}
            columns={benchmarkColumns}
          />
        }
      >
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1" role="group" aria-label="Métrica de comparação">
              {(["amendments", "quota", "total"] as const).map((m) => {
                const active = metric === m;
                return (
                  <button
                    key={m}
                    type="button"
                    aria-pressed={active}
                    onClick={() => {
                      setSelectedPeer(null);
                      onMetricChange(m);
                    }}
                    className={cn(
                      "min-h-11 rounded-md border px-3 py-2 text-sm font-medium transition-colors",
                      active
                        ? "border-ink bg-ink text-surface"
                        : "border-rule bg-ground text-ink hover:border-ink",
                    )}
                  >
                    {PEER_METRIC_LABELS[m]}
                  </button>
                );
              })}
            </div>

            {dist.person_is_active && (
              <div className="flex flex-wrap gap-1" role="group" aria-label="Conjunto de pares">
                {(["active", "all"] as const).map((p) => {
                  const active = period === p;
                  return (
                    <button
                      key={p}
                      type="button"
                      aria-pressed={active}
                      onClick={() => {
                        setSelectedPeer(null);
                        onPeriodChange(p);
                      }}
                      className={cn(
                        "min-h-11 rounded-md border px-3 py-2 text-sm font-medium transition-colors",
                        active
                          ? "border-amendment bg-amendment-soft text-ink"
                          : "border-rule bg-surface text-muted-foreground hover:text-ink",
                      )}
                    >
                      {PEER_PERIOD_LABELS[p]}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="flex flex-col gap-2 rounded-md border border-rule bg-ground p-3">
            <div className="flex items-center gap-3">
              <Avatar name={dist.name} src={photoUrl} size="sm" decorative />
              <p className="text-body font-medium text-ink" data-testid="peer-summary-copy">
                {summaryCopy}
              </p>
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-caption">
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block h-3 w-4 rounded-xs border border-rule bg-chart-neutral opacity-30" aria-hidden="true" />
                <span>
                  Faixa central P25–P75: {formatCurrency(dist.p25_brl)} – {formatCurrency(dist.p75_brl)}
                </span>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block h-3 w-0.5 bg-ink" aria-hidden="true" />
                <span>Mediana: {formatCurrency(dist.median_brl)}</span>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className={cn("inline-block size-3 rounded-full", highlightBgClass)} aria-hidden="true" />
                <span className="font-semibold text-ink">{dist.name}</span>
              </span>
            </div>
          </div>

          <svg
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            className="h-auto w-full max-w-full"
            role="group"
            aria-label={`Distribuição de ${PEER_METRIC_LABELS[metric]} entre pares de ${houseName}`}
            data-testid="peer-beeswarm-svg"
          >
            {/* IQR band (P25 to P75) */}
            <rect
              x={iqrLeft}
              y={layout.plotTop}
              width={iqrWidth}
              height={layout.plotBottom - layout.plotTop}
              fill="var(--chart-neutral)"
              fillOpacity={0.14}
            />
            <line
              x1={layout.xP25}
              x2={layout.xP25}
              y1={layout.plotTop}
              y2={layout.plotBottom}
              stroke="var(--rule)"
              strokeDasharray="2 2"
            />
            <line
              x1={layout.xP75}
              x2={layout.xP75}
              y1={layout.plotTop}
              y2={layout.plotBottom}
              stroke="var(--rule)"
              strokeDasharray="2 2"
            />

            {/* Baseline axis */}
            <line
              x1={layout.plotLeft}
              x2={layout.plotRight}
              y1={layout.plotBottom}
              y2={layout.plotBottom}
              stroke="var(--rule)"
            />

            {/* Median rule */}
            <line
              x1={layout.xMedian}
              x2={layout.xMedian}
              y1={layout.plotTop - 6}
              y2={layout.plotBottom + 4}
              stroke="var(--ink)"
              strokeWidth={1.75}
              strokeDasharray="4 3"
            />

            {/* X-axis ticks */}
            {layout.ticks.map((tick) => (
              <g key={tick.value}>
                <line
                  x1={tick.x}
                  x2={tick.x}
                  y1={layout.plotBottom}
                  y2={layout.plotBottom + 4}
                  stroke="var(--muted-foreground)"
                />
                <text
                  x={tick.x}
                  y={layout.plotBottom + 19}
                  textAnchor="middle"
                  fill="var(--muted-foreground)"
                  fontSize={11}
                  className="font-mono"
                >
                  {tick.label}
                </text>
              </g>
            ))}

            {/* Peer dots (selected parliamentarian rendered last, on top) */}
            {layout.dots.map((dot) => {
              const isInspected = selectedPeer?.personId === dot.personId;
              if (dot.isSelected) {
                return (
                  <g
                    key={dot.personId}
                    role="button"
                    tabIndex={0}
                    aria-label={`${dot.name} (selecionado): ${formatCurrency(dot.brl)}`}
                    onClick={() => setSelectedPeer(dot)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelectedPeer(dot);
                      }
                    }}
                    className="cursor-pointer"
                  >
                    <circle
                      cx={dot.cx}
                      cy={dot.cy}
                      r={dot.r + 3.5}
                      fill="var(--surface)"
                      stroke="var(--ink)"
                      strokeWidth={2}
                    />
                    <circle
                      cx={dot.cx}
                      cy={dot.cy}
                      r={dot.r}
                      fill={highlightColor}
                    />
                  </g>
                );
              }
              return (
                <circle
                  key={dot.personId}
                  cx={dot.cx}
                  cy={dot.cy}
                  r={isInspected ? dot.r + 2 : dot.r}
                  fill={isInspected ? "var(--ink)" : "var(--chart-neutral)"}
                  fillOpacity={isInspected ? 1 : dist.scope_count > 400 ? 0.55 : 0.78}
                  stroke={isInspected ? "var(--surface)" : "none"}
                  strokeWidth={isInspected ? 1.5 : 0}
                  className="cursor-pointer"
                  onClick={() => setSelectedPeer(dot)}
                />
              );
            })}
          </svg>

          <div
            className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-rule bg-ground px-3 py-2 text-caption"
            aria-live="polite"
            data-testid="peer-dot-inspector"
          >
            {selectedPeer ? (
              <>
                <span className="text-ink">
                  <strong>{selectedPeer.name}</strong>
                  {partyUf(selectedPeer.party, selectedPeer.uf)
                    ? ` · ${partyUf(selectedPeer.party, selectedPeer.uf)}`
                    : ""}
                  {" · "}
                  <span className="font-mono tabular-nums">
                    <Money value={selectedPeer.brl} />
                  </span>
                </span>
                {selectedPeer.personId !== dist.person_id && (
                  <Link
                    to={`/people/${selectedPeer.personId}`}
                    className="inline-flex min-h-11 items-center font-bold text-amendment"
                  >
                    Ver ficha →
                  </Link>
                )}
              </>
            ) : (
              <span>Toque ou clique em qualquer ponto para comparar outro(a) parlamentar.</span>
            )}
          </div>

          <p className="text-caption">
            Valores líquidos (estornos e reembolsos descontados) sobre todo o período carregado; parlamentares com mais mandatos acumulam mais anos. Não inclui autores coletivos nem códigos pendentes de identificação.
          </p>
        </div>
      </ChartCard>
    </div>
  );
}

export function PeerBeeswarmChart({
  personId,
  photoUrl,
  defaultActive,
}: {
  personId: number;
  photoUrl: string | null;
  defaultActive: boolean;
}) {
  const [metric, setMetric] = useState<PeerMetric>("amendments");
  const [period, setPeriod] = useState<PeerPeriod>(defaultActive ? "active" : "all");

  const query = useQuery<PeerDistribution>({
    queryKey: ["peer-distribution", personId, metric, period],
    queryFn: () => api.people.peerDistribution(personId, { metric, period }),
    staleTime: 60_000,
  });

  return (
    <QueryState
      query={query}
      notFoundTitle="Comparação com pares indisponível"
      notFoundLevel="section"
    >
      {(dist) => (
        <PeerDistributionBody
          dist={dist}
          photoUrl={photoUrl}
          metric={metric}
          period={period}
          onMetricChange={setMetric}
          onPeriodChange={setPeriod}
        />
      )}
    </QueryState>
  );
}
