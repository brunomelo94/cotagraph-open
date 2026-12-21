import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { scaleLinear, scaleLog } from "d3-scale";
import type { IndicatorRow, IndicatorSummary } from "@/api/types";
import { Badge } from "@/components/ds/Badge";
import { ChartCard } from "@/components/ds/ChartCard";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { Money } from "@/components/ds/Money";
import { MethodologyReminder } from "@/components/indicators/MethodologyBanner";
import {
  LEGAL_NATURE_SHAPES,
  buildIndicatorScatter,
  type AxisSpec,
  type MarkerShape,
  type ScatterPoint,
} from "@/lib/indicatorChart";
import { LEGAL_NATURE_GROUPS, legalNatureGroupLabel } from "@/lib/labels";
import { formatNumber } from "@/utils/format";

const SVG_W = 720;
const SVG_H = 320;
const MARGIN = { top: 20, right: 24, bottom: 52, left: 74 };

function buildScale(axis: AxisSpec, domain: [number, number], range: [number, number]) {
  return axis.scale === "log"
    ? scaleLog().domain(domain).range(range)
    : scaleLinear().domain(domain).range(range);
}

function selectTicks(
  axis: AxisSpec,
  domain: [number, number],
  scale: ReturnType<typeof buildScale>,
  minPixelGap: number,
): number[] {
  let raw: number[];
  if (axis.isDiscrete) {
    const start = Math.ceil(domain[0]);
    const end = Math.floor(domain[1]);
    raw = [];
    for (let v = start; v <= end; v += 1) raw.push(v);
  } else if (axis.scale === "log") {
    raw = scale.ticks(5);
    if (raw.length === 0) raw = [domain[0], domain[1]];
  } else {
    raw = scale.ticks(5);
  }

  const kept: number[] = [];
  let lastPx = -Infinity;
  const sorted = [...raw].sort((a, b) => scale(a) - scale(b));
  for (const t of sorted) {
    const px = scale(t);
    if (px < Math.min(scale(domain[0]), scale(domain[1])) - 2) continue;
    if (px > Math.max(scale(domain[0]), scale(domain[1])) + 2) continue;
    if (px - lastPx >= minPixelGap) {
      kept.push(t);
      lastPx = px;
    }
  }
  return kept;
}

function MarkerGlyph({
  shape,
  cx,
  cy,
  r,
  fill,
  stroke,
  strokeWidth,
  fillOpacity,
}: {
  shape: MarkerShape;
  cx: number;
  cy: number;
  r: number;
  fill: string;
  stroke: string;
  strokeWidth: number;
  fillOpacity: number;
}) {
  switch (shape) {
    case "triangle":
      return (
        <polygon
          points={`${cx},${cy - r * 1.15} ${cx + r},${cy + r * 0.85} ${cx - r},${cy + r * 0.85}`}
          fill={fill}
          fillOpacity={fillOpacity}
          stroke={stroke}
          strokeWidth={strokeWidth}
        />
      );
    case "square":
      return (
        <rect
          x={cx - r * 0.85}
          y={cy - r * 0.85}
          width={r * 1.7}
          height={r * 1.7}
          rx={1.5}
          fill={fill}
          fillOpacity={fillOpacity}
          stroke={stroke}
          strokeWidth={strokeWidth}
        />
      );
    case "diamond":
      return (
        <polygon
          points={`${cx},${cy - r * 1.15} ${cx + r * 1.15},${cy} ${cx},${cy + r * 1.15} ${cx - r * 1.15},${cy}`}
          fill={fill}
          fillOpacity={fillOpacity}
          stroke={stroke}
          strokeWidth={strokeWidth}
        />
      );
    default:
      return (
        <circle
          cx={cx}
          cy={cy}
          r={r}
          fill={fill}
          fillOpacity={fillOpacity}
          stroke={stroke}
          strokeWidth={strokeWidth}
        />
      );
  }
}

function LegendGlyph({ shape, colorVar }: { shape: MarkerShape; colorVar: string }) {
  return (
    <svg width={14} height={14} viewBox="0 0 14 14" aria-hidden="true" className="shrink-0">
      <MarkerGlyph
        shape={shape}
        cx={7}
        cy={7}
        r={4.5}
        fill={colorVar}
        stroke="var(--surface)"
        strokeWidth={1}
        fillOpacity={0.95}
      />
    </svg>
  );
}

const tableColumns = (xLabel: string, yLabel: string, xFmt: (v: number) => string, yFmt: (v: number) => string): Column<ScatterPoint>[] => [
  { id: "rank", header: "#", kind: "number", value: (p) => p.rank },
  { id: "title", header: "Entidade principal", kind: "link", value: (p) => p.title, href: (p) => p.primaryHref },
  { id: "nature", header: "Natureza jurídica", kind: "text", value: (p) => legalNatureGroupLabel(p.group) },
  { id: "x", header: xLabel, kind: "text", value: (p) => xFmt(p.rawX) },
  { id: "y", header: yLabel, kind: "text", value: (p) => yFmt(p.rawY) },
];

export function IndicatorScatter({
  indicator,
  rows,
  total,
  loading,
}: {
  indicator: IndicatorSummary;
  rows: readonly IndicatorRow[];
  total: number;
  loading?: boolean;
}) {
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const model = useMemo(() => buildIndicatorScatter(indicator.code, rows), [indicator.code, rows]);

  const xScale = useMemo(
    () => buildScale(model.xAxis, model.xDomain, [MARGIN.left, SVG_W - MARGIN.right]),
    [model.xAxis, model.xDomain],
  );
  const yScale = useMemo(
    () => buildScale(model.yAxis, model.yDomain, [SVG_H - MARGIN.bottom, MARGIN.top]),
    [model.yAxis, model.yDomain],
  );

  const xTicks = useMemo(
    () => selectTicks(model.xAxis, model.xDomain, xScale, 78),
    [model.xAxis, model.xDomain, xScale],
  );
  const yTicks = useMemo(
    () => selectTicks(model.yAxis, model.yDomain, yScale, 32),
    [model.yAxis, model.yDomain, yScale],
  );

  if (loading && rows.length === 0) {
    return (
      <div role="status" aria-busy="true" aria-label="Carregando gráfico do indicador" className="h-64 animate-pulse rounded-md bg-rule" />
    );
  }

  if (model.points.length === 0) return null;

  const selectedPoint = model.points.find((p) => p.id === selectedId) ?? null;
  const presentGroups = LEGAL_NATURE_GROUPS.filter((g) => model.points.some((p) => p.group === g));

  const xThresholdPx =
    model.xAxis.threshold != null &&
    model.xAxis.threshold >= model.xDomain[0] &&
    model.xAxis.threshold <= model.xDomain[1]
      ? xScale(model.xAxis.threshold)
      : null;

  const yThresholdPx =
    model.yAxis.threshold != null &&
    model.yAxis.threshold >= model.yDomain[0] &&
    model.yAxis.threshold <= model.yDomain[1]
      ? yScale(model.yAxis.threshold)
      : null;

  return (
    <ChartCard
      title="Distribuição estatística dos registros"
      sources={
        <div className="flex flex-col gap-3">
          <p>
            {model.xAxis.label} × {model.yAxis.label}. Fontes: {indicator.sources.join(", ")}.
          </p>
          <MethodologyReminder />
        </div>
      }
      table={
        <DataTable
          caption={`Resumo gráfico: ${indicator.title}`}
          columns={tableColumns(model.xAxis.label, model.yAxis.label, model.xAxis.format, model.yAxis.format)}
          rows={model.points.slice(0, 50)}
          rowKey={(p) => p.id}
        />
      }
    >
      <div className="flex flex-col gap-3" data-testid="indicator-scatter-card">
        <div className="flex flex-wrap items-center justify-between gap-2 text-caption">
          <span>
            {total > rows.length
              ? `Exibindo os ${formatNumber(rows.length)} primeiros registros por posição (de ${formatNumber(total)} linhas nos filtros atuais).`
              : `${formatNumber(model.points.length)} ${model.points.length === 1 ? "registro exibido" : "registros exibidos"} nos filtros atuais.`}
          </span>
          {(model.xAxis.thresholdLabel || model.yAxis.thresholdLabel) && (
            <span className="inline-flex flex-wrap items-center gap-3">
              {model.xAxis.thresholdLabel && (
                <span className="inline-flex items-center gap-1.5">
                  <span aria-hidden className="inline-block h-3 w-0 border-l-2 border-dashed border-chart-6" />
                  {model.xAxis.thresholdLabel}
                </span>
              )}
              {model.yAxis.thresholdLabel && (
                <span className="inline-flex items-center gap-1.5">
                  <span aria-hidden className="inline-block h-0 w-4 border-t-2 border-dashed border-chart-6" />
                  {model.yAxis.thresholdLabel}
                </span>
              )}
            </span>
          )}
        </div>

        <div className="w-full overflow-hidden">
          <svg
            viewBox={`0 0 ${SVG_W} ${SVG_H}`}
            className="h-auto w-full max-w-full"
            role="group"
            aria-label={`Gráfico de dispersão: ${indicator.title}`}
          >
            {/* Horizontal grid lines */}
            {yTicks.map((t) => {
              const py = yScale(t);
              return (
                <g key={`yt-${t}`}>
                  <line
                    x1={MARGIN.left}
                    x2={SVG_W - MARGIN.right}
                    y1={py}
                    y2={py}
                    stroke="var(--rule)"
                    strokeWidth={1}
                  />
                  <text
                    x={MARGIN.left - 8}
                    y={py + 4}
                    textAnchor="end"
                    fontSize={11}
                    fill="var(--muted-foreground)"
                  >
                    {model.yAxis.format(t)}
                  </text>
                </g>
              );
            })}

            {/* Vertical grid lines & X ticks */}
            {xTicks.map((t) => {
              const px = xScale(t);
              return (
                <g key={`xt-${t}`}>
                  <line
                    x1={px}
                    x2={px}
                    y1={MARGIN.top}
                    y2={SVG_H - MARGIN.bottom}
                    stroke="var(--rule)"
                    strokeWidth={1}
                  />
                  <text
                    x={px}
                    y={SVG_H - MARGIN.bottom + 18}
                    textAnchor="middle"
                    fontSize={11}
                    fill="var(--muted-foreground)"
                  >
                    {model.xAxis.format(t)}
                  </text>
                </g>
              );
            })}

            {/* Axis titles */}
            <text
              x={(MARGIN.left + SVG_W - MARGIN.right) / 2}
              y={SVG_H - 8}
              textAnchor="middle"
              fontSize={11}
              fill="var(--muted-foreground)"
            >
              {model.xAxis.label}
            </text>
            <text
              x={MARGIN.left}
              y={12}
              textAnchor="start"
              fontSize={11}
              fill="var(--muted-foreground)"
            >
              {model.yAxis.label}
            </text>

            {/* Threshold reference lines */}
            {xThresholdPx !== null && (
              <line
                x1={xThresholdPx}
                x2={xThresholdPx}
                y1={MARGIN.top}
                y2={SVG_H - MARGIN.bottom}
                stroke="var(--chart-6)"
                strokeWidth={1.5}
                strokeDasharray="5 4"
                aria-hidden="true"
              />
            )}
            {yThresholdPx !== null && (
              <line
                x1={MARGIN.left}
                x2={SVG_W - MARGIN.right}
                y1={yThresholdPx}
                y2={yThresholdPx}
                stroke="var(--chart-6)"
                strokeWidth={1.5}
                strokeDasharray="5 4"
                aria-hidden="true"
              />
            )}

            {/* Scatter points */}
            {model.points.map((pt) => {
              const cx = xScale(pt.x);
              const cy = yScale(pt.y);
              if (!Number.isFinite(cx) || !Number.isFinite(cy)) return null;
              const isSelected = selectedId === pt.id;
              const isTop3 = model.extremeIds.has(pt.id);
              const r = isSelected ? 7.5 : isTop3 ? 6 : 4.5;

              return (
                <g
                  key={pt.id}
                  role="button"
                  tabIndex={0}
                  aria-label={`#${pt.rank} ${pt.title}, ${model.xAxis.format(pt.rawX)}, ${model.yAxis.format(pt.rawY)}`}
                  aria-pressed={isSelected}
                  onClick={() => setSelectedId((prev) => (prev === pt.id ? null : pt.id))}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelectedId((prev) => (prev === pt.id ? null : pt.id));
                    }
                  }}
                  className="cursor-pointer outline-none"
                >
                  <MarkerGlyph
                    shape={pt.shape}
                    cx={cx}
                    cy={cy}
                    r={r}
                    fill={pt.colorVar}
                    fillOpacity={isSelected ? 1 : 0.78}
                    stroke={isSelected ? "var(--ink)" : "var(--surface)"}
                    strokeWidth={isSelected ? 2.5 : 1}
                  />
                </g>
              );
            })}
          </svg>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-rule pt-2 text-caption">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
            {presentGroups.map((g) => {
              const style = LEGAL_NATURE_SHAPES[g];
              return (
                <span key={g} className="inline-flex items-center gap-1.5 text-muted-foreground">
                  <LegendGlyph shape={style.shape} colorVar={style.cssVar} />
                  <span>{style.label}</span>
                </span>
              );
            })}
          </div>
          <span className="text-caption text-muted-foreground">Toque ou selecione um ponto para ver detalhes.</span>
        </div>

        {model.omittedCount > 0 && (
          <p className="text-caption">
            {formatNumber(model.omittedCount)} {model.omittedCount === 1 ? "registro com valor ≤ 0 omitido" : "registros com valor ≤ 0 omitidos"} da escala logarítmica; todos constam na tabela abaixo.
          </p>
        )}

        {selectedPoint && (
          <div
            data-testid="indicator-scatter-selection"
            className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-rule bg-ground p-3"
          >
            <div className="flex min-w-0 flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="neutral">#{selectedPoint.rank}</Badge>
                {selectedPoint.primaryHref ? (
                  <Link to={selectedPoint.primaryHref} className="font-bold text-amendment underline">
                    {selectedPoint.title}
                  </Link>
                ) : (
                  <span className="font-bold text-ink">{selectedPoint.title}</span>
                )}
              </div>
              <p className="text-caption">
                {selectedPoint.subtitle}
                {selectedPoint.secondaryLabel && (
                  <>
                    {" · "}
                    {selectedPoint.secondaryHref ? (
                      <Link to={selectedPoint.secondaryHref} className="text-amendment underline">
                        {selectedPoint.secondaryLabel}
                      </Link>
                    ) : (
                      selectedPoint.secondaryLabel
                    )}
                  </>
                )}
              </p>
              <p className="text-caption font-mono tabular-nums text-ink">
                {model.xAxis.label}: {model.xAxis.format(selectedPoint.rawX)} · {model.yAxis.label}: {model.yAxis.format(selectedPoint.rawY)} · Medida: <Money value={selectedPoint.row.measure_brl} mode="full" />
              </p>
            </div>
            <button
              type="button"
              onClick={() => setSelectedId(null)}
              className="min-h-11 rounded-md border border-rule bg-surface px-3 text-caption font-semibold text-ink"
            >
              Fechar
            </button>
          </div>
        )}
      </div>
    </ChartCard>
  );
}
