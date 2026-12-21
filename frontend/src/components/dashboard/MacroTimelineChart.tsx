import { useMemo, useState } from "react";
import { scaleLinear } from "d3-scale";
import type { StatsTimeline } from "@/api/types";
import { ChartCard } from "@/components/ds/ChartCard";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { Money } from "@/components/ds/Money";
import {
  AMENDMENT_SERIES,
  TIMELINE_STEPS,
  buildTimelineModel,
  formatTimelineCaveat,
  formatTimelineStepCopy,
  type TimelineValueMode,
  type TimelineYearModel,
} from "@/lib/timelineChart";
import { cn } from "@/lib/utils";
import { formatCurrency, formatNumber } from "@/utils/format";

const SVG_W = 640;
const SVG_H = 290;
const MARGIN = { top: 18, right: 16, bottom: 34, left: 66 };

const tableColumns: Column<TimelineYearModel>[] = [
  {
    id: "year",
    header: "Ano",
    kind: "text",
    value: (r) => (r.partial ? `${r.year}*` : String(r.year)),
  },
  {
    id: "finalidade_definida",
    header: "Finalidade def.",
    kind: "money",
    value: (r) => r.segments.find((s) => s.type === "finalidade_definida")?.valueBrl ?? 0,
  },
  {
    id: "transferencia_especial",
    header: "Emendas Pix",
    kind: "money",
    value: (r) => r.segments.find((s) => s.type === "transferencia_especial")?.valueBrl ?? 0,
  },
  {
    id: "bancada",
    header: "Bancada",
    kind: "money",
    value: (r) => r.segments.find((s) => s.type === "bancada")?.valueBrl ?? 0,
  },
  {
    id: "comissao",
    header: "Comissão",
    kind: "money",
    value: (r) => r.segments.find((s) => s.type === "comissao")?.valueBrl ?? 0,
  },
  {
    id: "relator",
    header: "Relator",
    kind: "money",
    value: (r) => r.segments.find((s) => s.type === "relator")?.valueBrl ?? 0,
  },
  {
    id: "amendment_total",
    header: "Total emendas",
    kind: "money",
    value: (r) => r.amendmentTotalBrl,
  },
  {
    id: "quota_total",
    header: "Cota parlamentar (líquido)",
    kind: "money",
    value: (r) => r.quotaTotalBrl,
  },
];

function selectYTicks(scale: ReturnType<typeof scaleLinear<number>>, maxDomain: number, minGapPx: number): number[] {
  const raw = scale.ticks(4);
  const kept: number[] = [];
  let lastPx = Infinity;
  for (const t of raw) {
    if (t < 0 || t > maxDomain * 1.02) continue;
    const py = scale(t);
    if (lastPx - py >= minGapPx) {
      kept.push(t);
      lastPx = py;
    }
  }
  return kept;
}

export function MacroTimelineChart({ timeline }: { timeline: StatsTimeline }) {
  const [mode, setMode] = useState<TimelineValueMode>("brl");
  const [stepIdx, setStepIdx] = useState(0);
  const [selectedYear, setSelectedYear] = useState<number | null>(null);

  const model = useMemo(() => buildTimelineModel(timeline, mode), [timeline, mode]);
  if (model.years.length === 0) return null;

  const activeStep = TIMELINE_STEPS[stepIdx] ?? TIMELINE_STEPS[0];
  const stepCopy = formatTimelineStepCopy(activeStep.id, model);
  const highlighted = new Set(activeStep.highlightedTypes);

  const defaultYear = model.years[model.years.length - 1]?.year ?? null;
  const inspectedYear =
    model.years.find((y) => y.year === (selectedYear ?? defaultYear)) ?? model.years[model.years.length - 1];

  const plotLeft = MARGIN.left;
  const plotRight = SVG_W - MARGIN.right;
  const plotTop = MARGIN.top;
  const plotBottom = SVG_H - MARGIN.bottom;
  const plotWidth = plotRight - plotLeft;

  const maxY = mode === "pct" ? 100 : Math.max(model.maxStackValue, 1);
  const yScale = scaleLinear()
    .domain([0, maxY])
    .range([plotBottom, plotTop]);
  if (mode === "brl") {
    yScale.nice(4);
  }
  const yDomainMax = yScale.domain()[1];
  const yTicks = selectYTicks(yScale, yDomainMax, 38);

  const count = model.years.length;
  const colSlot = plotWidth / count;
  const barWidth = Math.min(48, Math.max(20, colSlot * 0.62));

  const quotaComparisonPct =
    model.totalAmendmentsBrl > 0
      ? Math.min(100, Math.max(1, (model.totalQuotaBrl / model.totalAmendmentsBrl) * 100))
      : 0;

  const spanTitle =
    model.firstYear != null && model.lastYear != null && model.firstYear !== model.lastYear
      ? `Emendas por tipo e Cota parlamentar (${model.firstYear}–${model.lastYear})`
      : "Emendas por tipo e Cota parlamentar";

  const caveat = formatTimelineCaveat(model);

  const selectStep = (nextIdx: number) => {
    setStepIdx(Math.max(0, Math.min(TIMELINE_STEPS.length - 1, nextIdx)));
  };

  const handleBarSelect = (year: number) => {
    setSelectedYear(year);
  };

  return (
    <div data-testid="macro-timeline-card">
      <ChartCard
        title={spanTitle}
        sources={
          <div className="flex flex-col gap-1">
            <p>
              Fontes: Portal da Transparência / CGU (SIOP, pagamentos de emendas), Câmara dos Deputados (CEAP) e Senado Federal (CEAPS).
            </p>
            <p>{caveat}</p>
          </div>
        }
        table={
          <div className="flex flex-col gap-2">
            <DataTable
              caption="Pagamentos anuais de emendas por modalidade e Cota parlamentar (valores líquidos)"
              rowKey={(r) => String(r.year)}
              rows={model.years}
              columns={tableColumns}
            />
            <p className="text-caption">{caveat}</p>
          </div>
        }
      >
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Etapas da leitura guiada">
              {TIMELINE_STEPS.map((step, i) => {
                const active = i === stepIdx;
                return (
                  <button
                    key={step.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => selectStep(i)}
                    className={cn(
                      "min-h-11 rounded-md border px-3 py-2 text-sm font-medium transition-colors",
                      active
                        ? "border-ink bg-ink text-surface"
                        : "border-rule bg-ground text-ink hover:border-ink",
                    )}
                  >
                    {step.pillLabel}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap gap-1" role="group" aria-label="Unidade do gráfico">
              {(
                [
                  ["brl", "Valores (R$)"],
                  ["pct", "Participação (%)"],
                ] as const
              ).map(([nextMode, label]) => {
                const active = mode === nextMode;
                return (
                  <button
                    key={nextMode}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setMode(nextMode)}
                    className={cn(
                      "min-h-11 rounded-md border px-3 py-2 text-sm font-medium transition-colors",
                      active
                        ? "border-amendment bg-amendment-soft text-ink"
                        : "border-rule bg-surface text-muted-foreground hover:text-ink",
                    )}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] lg:items-start">
            <div className="order-2 flex flex-col justify-between gap-4 rounded-md border border-rule bg-ground p-4 lg:order-1">
              <div className="flex flex-col gap-2" aria-live="polite" data-testid="timeline-narrative">
                <span className="text-label text-muted-foreground">
                  Passo {stepIdx + 1} de {TIMELINE_STEPS.length}
                </span>
                <h3 className="font-display text-xl font-semibold leading-snug text-ink">
                  {stepCopy.title}
                </h3>
                <p className="text-body text-ink">{stepCopy.body}</p>
              </div>

              {activeStep.id === "scale" && (
                <div
                  className="flex flex-col gap-2 rounded-md border border-rule bg-surface p-3"
                  data-testid="timeline-scale-callout"
                >
                  <span className="text-label text-muted-foreground">Escala acumulada no período</span>
                  <div className="flex flex-col gap-1.5 text-caption">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-ink">Emendas (total pago)</span>
                      <span className="font-mono tabular-nums text-ink">
                        <Money value={model.totalAmendmentsBrl} />
                      </span>
                    </div>
                    <div className="h-2.5 w-full overflow-hidden rounded-sm bg-ground">
                      <div className="h-full w-full rounded-sm bg-chart-1" />
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2">
                      <span className="text-ink">Cota parlamentar (Câmara + Senado)</span>
                      <span className="font-mono tabular-nums text-ink">
                        <Money value={model.totalQuotaBrl} />
                      </span>
                    </div>
                    <div className="h-2.5 w-full overflow-hidden rounded-sm bg-ground">
                      <div
                        className="h-full rounded-sm bg-chart-2"
                        style={{ width: `${quotaComparisonPct}%` }}
                      />
                    </div>
                  </div>
                </div>
              )}

              <div className="flex items-center justify-between gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => selectStep(stepIdx - 1)}
                  disabled={stepIdx === 0}
                  className="min-h-11 rounded-md border border-rule bg-surface px-3 py-2 text-sm font-medium text-ink disabled:opacity-40"
                >
                  ← Anterior
                </button>
                <button
                  type="button"
                  onClick={() => selectStep(stepIdx + 1)}
                  disabled={stepIdx === TIMELINE_STEPS.length - 1}
                  className="min-h-11 rounded-md border border-rule bg-surface px-3 py-2 text-sm font-medium text-ink disabled:opacity-40"
                >
                  Próximo →
                </button>
              </div>
            </div>

            <div className="order-1 flex min-w-0 flex-col gap-3 lg:order-2">
              <div className="flex flex-wrap gap-x-4 gap-y-1.5 text-caption">
                {AMENDMENT_SERIES.map((s) => {
                  const dimmed = !highlighted.has(s.type);
                  return (
                    <span
                      key={s.type}
                      className={cn("inline-flex items-center gap-1.5 transition-opacity", dimmed && "opacity-45")}
                    >
                      <span className={cn("inline-block size-3 shrink-0 rounded-xs", s.bgClass)} aria-hidden="true" />
                      <span className="text-ink">{s.shortLabel}</span>
                    </span>
                  );
                })}
              </div>

              <svg
                viewBox={`0 0 ${SVG_W} ${SVG_H}`}
                className="h-auto w-full max-w-full"
                role="group"
                aria-label="Gráfico de barras empilhadas mostrando os pagamentos anuais de emendas por modalidade"
                data-testid="timeline-svg"
              >
                {yTicks.map((t) => {
                  const y = yScale(t);
                  const tickLabel = mode === "pct" ? `${Math.round(t)}%` : formatCurrency(t);
                  return (
                    <g key={t}>
                      <line
                        x1={plotLeft}
                        x2={plotRight}
                        y1={y}
                        y2={y}
                        stroke="var(--rule)"
                        strokeDasharray={t === 0 ? undefined : "3 3"}
                      />
                      <text
                        x={plotLeft - 8}
                        y={y + 4}
                        textAnchor="end"
                        fill="var(--muted-foreground)"
                        fontSize={11}
                        className="font-mono"
                      >
                        {tickLabel}
                      </text>
                    </g>
                  );
                })}

                {model.years.map((yr, idx) => {
                  const cx = plotLeft + colSlot * (idx + 0.5);
                  const x = cx - barWidth / 2;
                  const isInspected = inspectedYear?.year === yr.year;
                  const label = yr.shortYear;

                  return (
                    <g
                      key={yr.year}
                      role="button"
                      tabIndex={0}
                      aria-label={`${yr.year}${yr.partial ? " (parcial)" : ""}: ${formatCurrency(yr.amendmentTotalBrl)} em emendas`}
                      aria-pressed={isInspected}
                      onClick={() => handleBarSelect(yr.year)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          handleBarSelect(yr.year);
                        }
                      }}
                      className="cursor-pointer"
                    >
                      <rect
                        x={cx - colSlot / 2}
                        y={plotTop}
                        width={colSlot}
                        height={plotBottom - plotTop}
                        fill="transparent"
                      />
                      {yr.segments.map((seg) => {
                        const topY = yScale(seg.y1);
                        const bottomY = yScale(seg.y0);
                        const height = Math.max(0, bottomY - topY);
                        if (height <= 0.3) return null;
                        const active = highlighted.has(seg.type);
                        return (
                          <rect
                            key={seg.type}
                            x={x}
                            y={topY}
                            width={barWidth}
                            height={height}
                            fill={seg.cssVar}
                            fillOpacity={active ? 0.94 : 0.25}
                            stroke={yr.partial ? "var(--surface)" : "none"}
                            strokeWidth={yr.partial ? 0.8 : 0}
                          />
                        );
                      })}
                      {isInspected && (
                        <rect
                          x={x - 2}
                          y={yScale(yr.segments[yr.segments.length - 1]?.y1 ?? 0) - 2}
                          width={barWidth + 4}
                          height={Math.max(4, plotBottom - yScale(yr.segments[yr.segments.length - 1]?.y1 ?? 0) + 2)}
                          fill="none"
                          stroke="var(--ink)"
                          strokeWidth={1.5}
                          rx={2}
                        />
                      )}
                      <text
                        x={cx}
                        y={plotBottom + 18}
                        textAnchor="middle"
                        fill={isInspected ? "var(--ink)" : "var(--muted-foreground)"}
                        fontWeight={isInspected ? 700 : 400}
                        fontSize={12}
                        className="font-mono"
                      >
                        {label}
                      </text>
                    </g>
                  );
                })}
              </svg>

              {inspectedYear && (
                <div
                  className="flex flex-col gap-2 rounded-md border border-rule bg-ground p-3"
                  data-testid="timeline-year-detail"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-mono text-sm font-bold text-ink">
                      {inspectedYear.year}
                      {inspectedYear.partial && inspectedYear.lastMonthLabel
                        ? ` (parcial até ${inspectedYear.lastMonthLabel})`
                        : ""}
                    </span>
                    <span className="text-caption">
                      Emendas: <strong className="text-ink"><Money value={inspectedYear.amendmentTotalBrl} /></strong>
                      {" · "}
                      Cota: <strong className="text-ink"><Money value={inspectedYear.quotaTotalBrl} /></strong>
                    </span>
                  </div>
                  <div className="grid grid-cols-1 gap-x-4 gap-y-1 text-caption sm:grid-cols-2">
                    {inspectedYear.segments.map((seg) => (
                      <div key={seg.type} className="flex items-center justify-between gap-2">
                        <span className="inline-flex min-w-0 items-center gap-1.5">
                          <span className={cn("inline-block size-2.5 shrink-0 rounded-xs", seg.bgClass)} aria-hidden="true" />
                          <span className="truncate text-ink">{seg.shortLabel}</span>
                        </span>
                        <span className="shrink-0 font-mono tabular-nums text-ink">
                          {formatCurrency(seg.valueBrl)} ({formatNumber(Number(seg.sharePct.toFixed(1)))}%)
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          <p className="text-caption">{caveat}</p>
        </div>
      </ChartCard>
    </div>
  );
}
