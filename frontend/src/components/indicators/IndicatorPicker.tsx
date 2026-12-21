import { Check } from "lucide-react";
import type { IndicatorSummary, IndicatorThreshold } from "@/api/types";
import { cn } from "@/lib/utils";
import { formatCurrencyFull, formatNumber } from "@/utils/format";
import { MethodologyReminder } from "./MethodologyBanner";

/** The indicators (nine) as cards: title, grain and the one-sentence rule; the selected one drives the table. */
export function IndicatorPicker({ indicators, selected, onSelect }: {
  indicators: IndicatorSummary[]; selected: string; onSelect: (code: string) => void;
}) {
  return (
    <ul aria-label="Indicadores" className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
      {indicators.map((ind) => {
        const active = ind.code === selected;
        return (
          <li key={ind.code} className="flex">
            <button
              type="button"
              aria-pressed={active}
              onClick={() => onSelect(ind.code)}
              className={cn(
                "flex min-h-11 w-full flex-col gap-2 rounded-md border bg-surface p-4 text-left",
                active ? "border-2 border-ink bg-ground" : "border-rule hover:border-ink",
              )}
            >
              <span className="flex items-center gap-2 text-label text-muted-foreground">
                {active && <Check aria-hidden className="size-4 shrink-0 text-ink" />}
                <span>{ind.grain}</span>
              </span>
              <span className="font-bold text-ink">{ind.title}</span>
              <span className="text-caption">{ind.formula}</span>
              <span className="text-label mt-auto text-muted-foreground">
                {formatNumber(ind.row_count)} {ind.row_count === 1 ? "linha" : "linhas"} nos dados carregados
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function thresholdValue(t: IndicatorThreshold): string {
  if (t.unit === "brl") return formatCurrencyFull(t.value);
  if (t.unit === "pct") return `${formatNumber(t.value)} %`;
  return formatNumber(t.value);
}

/**
 * How the selected indicator is calculated: the formula, every threshold (they are constants of the
 * database views, shown so a list can be cited — ADR-024 §4) and what the rows are ranked by.
 */
export function IndicatorDetail({ indicator }: { indicator: IndicatorSummary }) {
  return (
    <div
      data-testid="indicator-detail"
      className="flex flex-col gap-3 rounded-md border border-rule bg-surface p-4"
    >
      <p className="text-body">{indicator.formula}</p>
      <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
        {indicator.thresholds.map((t) => (
          <div key={t.label} className="flex min-w-0 flex-col gap-0.5">
            <dt className="text-label text-muted-foreground">{t.label}</dt>
            <dd className="font-mono tabular-nums">{thresholdValue(t)}</dd>
          </div>
        ))}
        <div className="flex min-w-0 flex-col gap-0.5">
          <dt className="text-label text-muted-foreground">Ordenado por</dt>
          <dd>{indicator.ranked_by}</dd>
        </div>
      </dl>
      <MethodologyReminder />
    </div>
  );
}
