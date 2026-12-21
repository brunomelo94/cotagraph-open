import { extent } from "d3-array";
import type { IndicatorRow, LegalNatureGroup } from "@/api/types";
import { payerRefHref } from "@/lib/indicators";
import { legalNatureGroupLabel, supplierEntityHref } from "@/lib/labels";
import { formatCurrency, formatNumber } from "@/utils/format";

export const INDICATOR_CODES = [
  "sobreposicao",
  "autor_unico",
  "concentracao_autor",
  "concentracao_coletiva",
  "cota_compartilhada",
  "fora_da_uf",
  "recorrencia",
  "inicio_recente",
  "dirigente_comum",
] as const;

export type MarkerShape = "circle" | "triangle" | "square" | "diamond";

export const LEGAL_NATURE_SHAPES: Record<
  LegalNatureGroup,
  { shape: MarkerShape; token: string; cssVar: string; label: string }
> = {
  for_profit: {
    shape: "circle",
    token: "chart-1",
    cssVar: "var(--chart-1)",
    label: legalNatureGroupLabel("for_profit"),
  },
  nonprofit: {
    shape: "triangle",
    token: "chart-3",
    cssVar: "var(--chart-3)",
    label: legalNatureGroupLabel("nonprofit"),
  },
  public: {
    shape: "square",
    token: "chart-4",
    cssVar: "var(--chart-4)",
    label: legalNatureGroupLabel("public"),
  },
  unknown: {
    shape: "diamond",
    token: "chart-2",
    cssVar: "var(--chart-2)",
    label: legalNatureGroupLabel("unknown"),
  },
};

export interface AxisSpec {
  label: string;
  scale: "log" | "linear";
  threshold?: number;
  thresholdLabel?: string;
  isDiscrete?: boolean;
  format: (v: number) => string;
}

export interface ScatterPoint {
  id: string;
  x: number;
  y: number;
  rawX: number;
  rawY: number;
  group: LegalNatureGroup;
  shape: MarkerShape;
  colorVar: string;
  rank: number;
  title: string;
  subtitle: string;
  primaryHref: string;
  secondaryLabel: string | null;
  secondaryHref: string;
  row: IndicatorRow;
}

export interface IndicatorScatterModel {
  xAxis: AxisSpec;
  yAxis: AxisSpec;
  xDomain: [number, number];
  yDomain: [number, number];
  points: ScatterPoint[];
  omittedCount: number;
  extremeIds: Set<string>;
}

/** Deterministic FNV-1a jitter in [-amplitude, +amplitude] so discrete integer axes don't stack marks vertically. */
export function deterministicJitter(rowKey: string, amplitude: number): number {
  let hash = 2166136261;
  for (let i = 0; i < rowKey.length; i++) {
    hash ^= rowKey.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  const unit = (hash >>> 0) / 4294967295; // [0, 1]
  return (unit * 2 - 1) * amplitude;
}

function formatPct(v: number): string {
  return `${new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 }).format(v)}%`;
}

function formatInt(v: number): string {
  return String(Math.round(v));
}

function formatDays(v: number): string {
  return `${formatNumber(Math.round(v))} d`;
}

interface IndicatorAxisMapping {
  xAxis: AxisSpec;
  yAxis: AxisSpec;
  getX: (r: IndicatorRow) => number | null;
  getY: (r: IndicatorRow) => number | null;
  jitterX?: number;
}

function mappingFor(code: string, rows: readonly IndicatorRow[]): IndicatorAxisMapping {
  switch (code) {
    case "autor_unico":
      return {
        xAxis: {
          label: "Total de emendas no ano (escala log)",
          scale: "log",
          threshold: 500_000,
          thresholdLabel: "Mínimo: R$ 500 mil",
          format: formatCurrency,
        },
        yAxis: {
          label: "Parcela do principal autor (%)",
          scale: "linear",
          threshold: 80,
          thresholdLabel: "Limite: 80%",
          format: formatPct,
        },
        getX: (r) => r.total_brl,
        getY: (r) => r.share_pct,
      };
    case "concentracao_autor":
      return {
        xAxis: {
          label: "Total de emendas do parlamentar no ano (escala log)",
          scale: "log",
          threshold: 5_000_000,
          thresholdLabel: "Mínimo: R$ 5 mi",
          format: formatCurrency,
        },
        yAxis: {
          label: "Parcela do principal beneficiário (%)",
          scale: "linear",
          threshold: 50,
          thresholdLabel: "Limite: 50%",
          format: formatPct,
        },
        getX: (r) => r.total_brl,
        getY: (r) => r.share_pct,
      };
    case "concentracao_coletiva":
      return {
        xAxis: {
          label: "Total de emendas no ano (escala log)",
          scale: "log",
          threshold: 5_000_000,
          thresholdLabel: "Mínimo: R$ 5 mi",
          format: formatCurrency,
        },
        yAxis: {
          label: "Parcela do principal autor coletivo (%)",
          scale: "linear",
          threshold: 80,
          thresholdLabel: "Limite: 80%",
          format: formatPct,
        },
        getX: (r) => r.total_brl,
        getY: (r) => r.share_pct,
      };
    case "sobreposicao":
      return {
        xAxis: {
          label: "Recebido de emendas (escala log)",
          scale: "log",
          threshold: 5_000,
          thresholdLabel: "Mínimo: R$ 5 mil",
          format: formatCurrency,
        },
        yAxis: {
          label: "Recebido da cota parlamentar (escala log)",
          scale: "log",
          threshold: 5_000,
          thresholdLabel: "Mínimo: R$ 5 mil",
          format: formatCurrency,
        },
        getX: (r) => r.amendment_brl,
        getY: (r) => r.quota_brl,
      };
    case "recorrencia":
      return {
        xAxis: {
          label: "Anos distintos com pagamento",
          scale: "linear",
          threshold: 3,
          thresholdLabel: "Mínimo: 3 anos",
          isDiscrete: true,
          format: formatInt,
        },
        yAxis: {
          label: "Total pago no período (escala log)",
          scale: "log",
          threshold: 500_000,
          thresholdLabel: "Mínimo: R$ 500 mil",
          format: formatCurrency,
        },
        getX: (r) => r.year_count,
        getY: (r) => r.total_brl,
        jitterX: 0.22,
      };
    case "inicio_recente":
      return {
        xAxis: {
          label: "Dias até o primeiro pagamento",
          scale: "linear",
          threshold: 365,
          thresholdLabel: "Máximo: 365 dias",
          format: formatDays,
        },
        yAxis: {
          label: "Total nos primeiros 12 meses (escala log)",
          scale: "log",
          threshold: 80_000,
          thresholdLabel: "Mínimo: R$ 80 mil",
          format: formatCurrency,
        },
        getX: (r) => r.days_to_first_payment,
        getY: (r) => r.total_brl,
      };
    case "dirigente_comum":
      // no threshold line: the rule has no money or share threshold; concentration is an attribute of the row
      return {
        xAxis: {
          label: "Menor parcela do parlamentar no recebido das entidades (%)",
          scale: "linear",
          format: (v) => `${Math.round(v)}%`,
        },
        yAxis: {
          label: "Total pago pelo parlamentar às entidades (escala log)",
          scale: "log",
          format: formatCurrency,
        },
        getX: (r) => r.share_pct,
        getY: (r) => r.total_brl,
      };
    case "cota_compartilhada":
      return {
        xAxis: {
          label: "Pagadores distintos da cota no ano",
          scale: "linear",
          threshold: 2,
          thresholdLabel: "2 a 3 pagadores",
          isDiscrete: true,
          format: formatInt,
        },
        yAxis: {
          label: "Total da cota no ano (escala log)",
          scale: "log",
          threshold: 100_000,
          thresholdLabel: "Mínimo: R$ 100 mil",
          format: formatCurrency,
        },
        getX: (r) => r.payer_count,
        getY: (r) => r.total_brl,
        jitterX: 0.18,
      };
    case "fora_da_uf": {
      const years = new Set(rows.map((r) => r.year).filter((y): y is number => y != null));
      const useRank = years.size <= 1;
      return {
        xAxis: useRank
          ? {
              label: "Posição no indicador (ordenado por valor)",
              scale: "linear",
              format: (v) => `#${Math.round(v)}`,
            }
          : {
              label: "Ano do pagamento",
              scale: "linear",
              isDiscrete: true,
              format: formatInt,
            },
        yAxis: {
          label: "Valor pago fora da UF no ano (escala log)",
          scale: "log",
          threshold: 100_000,
          thresholdLabel: "Mínimo: R$ 100 mil",
          format: formatCurrency,
        },
        getX: (r) => (useRank ? r.rank : r.year),
        getY: (r) => r.total_brl,
        jitterX: useRank ? 0 : 0.22,
      };
    }
    default:
      return {
        xAxis: { label: "Posição", scale: "linear", format: (v) => `#${Math.round(v)}` },
        yAxis: { label: "Total (escala log)", scale: "log", format: formatCurrency },
        getX: (r) => r.rank,
        getY: (r) => r.total_brl,
      };
  }
}

function computeDomain(values: number[], axis: AxisSpec): [number, number] {
  if (values.length === 0) {
    if (axis.scale === "log") {
      const base = axis.threshold && axis.threshold > 0 ? axis.threshold : 10_000;
      return [base * 0.5, base * 20];
    }
    if (axis.threshold != null) return [0, Math.max(10, axis.threshold * 1.2)];
    return [0, 100];
  }

  const [minVal, maxVal] = extent(values) as [number, number];

  if (axis.scale === "log") {
    const t = axis.threshold && axis.threshold > 0 ? axis.threshold : minVal;
    const lo = Math.max(1, Math.min(minVal, t) * 0.72);
    const hi = Math.max(lo * 2, Math.max(maxVal, t) * 1.38);
    return [lo, hi];
  }

  if (axis.isDiscrete) {
    const lo = Math.floor(minVal) - 0.5;
    const hi = Math.ceil(maxVal) + 0.5;
    return [lo, Math.max(lo + 1, hi)];
  }

  if (axis.threshold === 50 || axis.threshold === 80) {
    const lo = Math.max(0, Math.floor(Math.min(minVal, axis.threshold) - 5));
    return [lo, 102];
  }

  if (axis.threshold === 365) {
    return [0, Math.max(380, maxVal + 15)];
  }

  if (minVal === maxVal) {
    return [Math.max(0, minVal - 1), maxVal + 1];
  }
  const pad = (maxVal - minVal) * 0.08;
  return [Math.max(0, minVal - pad), maxVal + pad];
}

export function buildIndicatorScatter(code: string, rows: readonly IndicatorRow[]): IndicatorScatterModel {
  const mapping = mappingFor(code, rows);
  const points: ScatterPoint[] = [];
  let omittedCount = 0;

  for (const r of rows) {
    const rawX = mapping.getX(r);
    const rawY = mapping.getY(r);
    if (rawX === null || rawY === null || !Number.isFinite(rawX) || !Number.isFinite(rawY)) {
      omittedCount += 1;
      continue;
    }
    if ((mapping.xAxis.scale === "log" && rawX <= 0) || (mapping.yAxis.scale === "log" && rawY <= 0)) {
      omittedCount += 1;
      continue;
    }

    const jitter = mapping.jitterX ? deterministicJitter(r.row_key, mapping.jitterX) : 0;
    const groupStyle = LEGAL_NATURE_SHAPES[r.legal_nature_group] ?? LEGAL_NATURE_SHAPES.unknown;

    const isAuthorPrimary = code === "concentracao_autor" || code === "dirigente_comum";
    const title = isAuthorPrimary && r.payer ? r.payer.name : r.supplier.name;
    const primaryHref = isAuthorPrimary && r.payer
      ? payerRefHref(r.payer.entity_id)
      : supplierEntityHref(r.supplier.entity_id);
    const secondaryLabel = isAuthorPrimary
      ? r.supplier.name
      : r.payer
        ? r.payer.name
        : r.payers.length > 0
          ? r.payers.map((p) => p.name).join(", ")
          : null;
    const secondaryHref = isAuthorPrimary
      ? supplierEntityHref(r.supplier.entity_id)
      : r.payer
        ? payerRefHref(r.payer.entity_id)
        : r.payers[0]
          ? payerRefHref(r.payers[0].entity_id)
          : "";

    points.push({
      id: r.row_key,
      x: rawX + jitter,
      y: rawY,
      rawX,
      rawY,
      group: r.legal_nature_group,
      shape: groupStyle.shape,
      colorVar: groupStyle.cssVar,
      rank: r.rank,
      title,
      subtitle: `${groupStyle.label}${r.year ? ` · ${r.year}` : ""}`,
      primaryHref,
      secondaryLabel,
      secondaryHref,
      row: r,
    });
  }

  const xDomain = computeDomain(
    points.map((p) => p.rawX),
    mapping.xAxis,
  );
  const yDomain = computeDomain(
    points.map((p) => p.rawY),
    mapping.yAxis,
  );

  const extremeIds = new Set(
    [...points]
      .sort((a, b) => a.rank - b.rank)
      .slice(0, 3)
      .map((p) => p.id),
  );

  return {
    xAxis: mapping.xAxis,
    yAxis: mapping.yAxis,
    xDomain,
    yDomain,
    points,
    omittedCount,
    extremeIds,
  };
}
