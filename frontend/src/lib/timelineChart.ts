import type { AmendmentType, StatsTimeline } from "@/api/types";
import { amendmentTypeLabel } from "@/lib/labels";
import { formatCurrency, formatNumber } from "@/utils/format";

export type TimelineValueMode = "brl" | "pct";
export type TimelineStepId = "overview" | "pix" | "collective" | "scale";

export interface SeriesMeta {
  type: AmendmentType;
  label: string;
  shortLabel: string;
  cssVar: string;
  bgClass: string;
}

export const AMENDMENT_SERIES: SeriesMeta[] = [
  {
    type: "finalidade_definida",
    label: amendmentTypeLabel("finalidade_definida"),
    shortLabel: "Finalidade def.",
    cssVar: "var(--chart-1)",
    bgClass: "bg-chart-1",
  },
  {
    type: "transferencia_especial",
    label: "Individual · Transferência especial (Pix)",
    shortLabel: "Emendas Pix",
    cssVar: "var(--chart-3)",
    bgClass: "bg-chart-3",
  },
  {
    type: "bancada",
    label: amendmentTypeLabel("bancada"),
    shortLabel: "Bancada",
    cssVar: "var(--chart-4)",
    bgClass: "bg-chart-4",
  },
  {
    type: "comissao",
    label: amendmentTypeLabel("comissao"),
    shortLabel: "Comissão",
    cssVar: "var(--chart-5)",
    bgClass: "bg-chart-5",
  },
  {
    type: "relator",
    label: amendmentTypeLabel("relator"),
    shortLabel: "Relator",
    cssVar: "var(--chart-6)",
    bgClass: "bg-chart-6",
  },
];

export interface TimelineStepSpec {
  id: TimelineStepId;
  pillLabel: string;
  label: string;
  highlightedTypes: AmendmentType[];
}

export const TIMELINE_STEPS: TimelineStepSpec[] = [
  {
    id: "overview",
    pillLabel: "1 · Visão geral",
    label: "Visão geral",
    highlightedTypes: ["finalidade_definida", "transferencia_especial", "bancada", "comissao", "relator"],
  },
  {
    id: "pix",
    pillLabel: "2 · Emendas Pix",
    label: "Emendas Pix",
    highlightedTypes: ["transferencia_especial"],
  },
  {
    id: "collective",
    pillLabel: "3 · Relator e Bancadas",
    label: "Relator e Bancadas",
    highlightedTypes: ["relator", "bancada", "comissao"],
  },
  {
    id: "scale",
    pillLabel: "4 · Emendas vs. Cota",
    label: "Emendas vs. Cota",
    highlightedTypes: ["finalidade_definida", "transferencia_especial", "bancada", "comissao", "relator"],
  },
];

export interface StackedSegment {
  type: AmendmentType;
  label: string;
  shortLabel: string;
  cssVar: string;
  bgClass: string;
  valueBrl: number;
  sharePct: number;
  y0: number;
  y1: number;
}

export interface TimelineYearModel {
  year: number;
  shortYear: string;
  partial: boolean;
  lastMonthLabel: string | null;
  amendmentTotalBrl: number;
  quotaTotalBrl: number;
  quotaCamaraBrl: number;
  quotaSenadoBrl: number;
  hasNegativeType: boolean;
  segments: StackedSegment[];
}

export interface TimelineModel {
  mode: TimelineValueMode;
  years: TimelineYearModel[];
  firstYear: number | null;
  lastYear: number | null;
  partialYear: number | null;
  partialLastMonthLabel: string | null;
  maxStackValue: number;
  totalAmendmentsBrl: number;
  totalQuotaBrl: number;
  quotaCamaraBrl: number;
  quotaSenadoBrl: number;
  quotaRatioPct: number;
  pixTotalBrl: number;
  pixSharePct: number;
  relatorPeakYear: { year: number; valueBrl: number } | null;
  peakAmendmentYear: { year: number; valueBrl: number } | null;
}

function formatYearMonth(isoDate: string | null): string | null {
  if (!isoDate) return null;
  const m = /^(\d{4})-(\d{2})/.exec(isoDate);
  return m ? `${m[2]}/${m[1]}` : null;
}

function formatMonthNumber(year: number, month: number | null): string | null {
  if (month == null) return null;
  return `${String(month).padStart(2, "0")}/${year}`;
}

export function buildTimelineModel(timeline: StatsTimeline, mode: TimelineValueMode): TimelineModel {
  const quotaByYear = new Map(timeline.quota_years.map((q) => [q.year, q]));
  const allYears = Array.from(
    new Set([
      ...timeline.amendment_years.map((a) => a.year),
      ...timeline.quota_years.map((q) => q.year),
    ]),
  ).sort((a, b) => a - b);

  const amByYear = new Map(timeline.amendment_years.map((a) => [a.year, a]));

  let totalAmendmentsBrl = 0;
  let totalQuotaBrl = 0;
  let quotaCamaraBrl = 0;
  let quotaSenadoBrl = 0;
  let pixTotalBrl = 0;
  let maxStackValue = mode === "pct" ? 100 : 0;
  let partialYear: number | null = null;
  let partialLastMonthLabel: string | null = null;
  let relatorPeakYear: { year: number; valueBrl: number } | null = null;
  let peakAmendmentYear: { year: number; valueBrl: number } | null = null;

  const years: TimelineYearModel[] = allYears.map((year) => {
    const am = amByYear.get(year);
    const qt = quotaByYear.get(year);
    const amTotal = am?.total_brl ?? 0;
    const qtTotal = qt?.total_brl ?? 0;
    const qtCamara = qt?.camara_brl ?? 0;
    const qtSenado = qt?.senado_brl ?? 0;

    totalAmendmentsBrl += amTotal;
    totalQuotaBrl += qtTotal;
    quotaCamaraBrl += qtCamara;
    quotaSenadoBrl += qtSenado;

    const pixVal = am?.by_type.transferencia_especial ?? 0;
    pixTotalBrl += pixVal;

    const relVal = am?.by_type.relator ?? 0;
    if (relVal > 0 && (!relatorPeakYear || relVal > relatorPeakYear.valueBrl)) {
      relatorPeakYear = { year, valueBrl: relVal };
    }
    if (!peakAmendmentYear || amTotal > peakAmendmentYear.valueBrl) {
      peakAmendmentYear = { year, valueBrl: amTotal };
    }

    const positiveValues = AMENDMENT_SERIES.map((s) => Math.max(0, am?.by_type[s.type] ?? 0));
    const positiveSum = positiveValues.reduce((acc, v) => acc + v, 0);
    const hasNegativeType = AMENDMENT_SERIES.some((s) => (am?.by_type[s.type] ?? 0) < 0);

    let cursor = 0;
    const segments: StackedSegment[] = AMENDMENT_SERIES.map((s, idx) => {
      const raw = am?.by_type[s.type] ?? 0;
      const pos = positiveValues[idx];
      const sharePct = positiveSum > 0 ? (pos / positiveSum) * 100 : 0;
      const delta = mode === "pct" ? sharePct : pos;
      const y0 = cursor;
      const y1 = cursor + delta;
      cursor = y1;
      return {
        type: s.type,
        label: s.label,
        shortLabel: s.shortLabel,
        cssVar: s.cssVar,
        bgClass: s.bgClass,
        valueBrl: raw,
        sharePct,
        y0,
        y1,
      };
    });

    if (mode === "brl" && cursor > maxStackValue) {
      maxStackValue = cursor;
    }

    const partial = Boolean(am?.partial || qt?.partial);
    const lastMonthLabel =
      formatYearMonth(am?.last_month ?? null) ?? formatMonthNumber(year, qt?.last_month ?? null);
    if (partial) {
      partialYear = year;
      partialLastMonthLabel = lastMonthLabel;
    }

    return {
      year,
      shortYear: `'${String(year).slice(-2)}${partial ? "*" : ""}`,
      partial,
      lastMonthLabel,
      amendmentTotalBrl: amTotal,
      quotaTotalBrl: qtTotal,
      quotaCamaraBrl: qtCamara,
      quotaSenadoBrl: qtSenado,
      hasNegativeType,
      segments,
    };
  });

  const firstYear = allYears[0] ?? null;
  const lastYear = allYears[allYears.length - 1] ?? null;
  const pixSharePct = totalAmendmentsBrl > 0 ? (pixTotalBrl / totalAmendmentsBrl) * 100 : 0;
  const quotaRatioPct = totalAmendmentsBrl > 0 ? (totalQuotaBrl / totalAmendmentsBrl) * 100 : 0;

  return {
    mode,
    years,
    firstYear,
    lastYear,
    partialYear,
    partialLastMonthLabel,
    maxStackValue,
    totalAmendmentsBrl,
    totalQuotaBrl,
    quotaCamaraBrl,
    quotaSenadoBrl,
    quotaRatioPct,
    pixTotalBrl,
    pixSharePct,
    relatorPeakYear,
    peakAmendmentYear,
  };
}

export function formatTimelineStepCopy(
  stepId: TimelineStepId,
  model: TimelineModel,
): { title: string; body: string } {
  const span =
    model.firstYear != null && model.lastYear != null
      ? model.firstYear === model.lastYear
        ? String(model.firstYear)
        : `${model.firstYear}–${model.lastYear}`
      : "período carregado";

  switch (stepId) {
    case "overview": {
      const peakNote = model.peakAmendmentYear
        ? ` O maior volume anual pago até agora foi em ${model.peakAmendmentYear.year} (${formatCurrency(model.peakAmendmentYear.valueBrl)}).`
        : "";
      return {
        title: `Pagamentos de emendas somam ${formatCurrency(model.totalAmendmentsBrl)} (${span})`,
        body: `O gráfico empilha as cinco modalidades orçamentárias por ano do pagamento líquido (estornos descontados).${peakNote}`,
      };
    }
    case "pix": {
      const shareStr = formatNumber(Number(model.pixSharePct.toFixed(1)));
      return {
        title: `Emendas Pix respondem por ${shareStr}% do total pago (${formatCurrency(model.pixTotalBrl)})`,
        body: "Criadas pela EC 105/2019, as Transferências Especiais seguem diretamente para estados e municípios sem necessidade de convênio prévio.",
      };
    }
    case "collective": {
      const peakRelator = model.relatorPeakYear
        ? ` As emendas de Relator atingiram o maior patamar em ${model.relatorPeakYear.year} (${formatCurrency(model.relatorPeakYear.valueBrl)}).`
        : "";
      return {
        title: "Relator, Bancada e Comissão mudam de peso ao longo da série",
        body: `Após decisão do STF sobre as emendas de Relator (ADPF 854, 2022), a execução passou a se redistribuir entre emendas individuais, de bancada estadual e de comissão.${peakRelator}`,
      };
    }
    case "scale": {
      const pctLabel =
        model.quotaRatioPct > 0 && model.quotaRatioPct < 1
          ? "menos de 1%"
          : `${formatNumber(Number(model.quotaRatioPct.toFixed(1)))}%`;
      return {
        title: `Cota parlamentar (${formatCurrency(model.totalQuotaBrl)}) equivale a ${pctLabel} das emendas`,
        body: `Enquanto a Cota parlamentar reembolsa despesas do mandato na Câmara e no Senado (${formatCurrency(model.totalQuotaBrl)} líquidos em ${span}), as emendas parlamentares direcionam recursos do orçamento federal (${formatCurrency(model.totalAmendmentsBrl)}).`,
      };
    }
  }
}

export function formatTimelineCaveat(model: TimelineModel): string {
  const base =
    "Valores pagos líquidos (estornos descontados), agrupados por ano do pagamento — uma emenda de 2022 paga em 2024 entra em 2024.";
  if (model.partialYear != null && model.partialLastMonthLabel) {
    return `${base} *Ano ${model.partialYear} parcial até ${model.partialLastMonthLabel}.`;
  }
  return base;
}
