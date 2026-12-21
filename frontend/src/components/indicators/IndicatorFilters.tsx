import { useEffect, useState } from "react";
import type { House, IndicatorFilters as Filters, IndicatorSummary } from "@/api/types";
import { PARTIES, STATES } from "@/constants/parliament";
import { authorKindOptions } from "@/lib/indicators";
import { AUTHOR_KIND_FILTER_LABELS, houseLabel, LEGAL_NATURE_GROUPS, legalNatureGroupLabel } from "@/lib/labels";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { TypeSelect } from "@/components/ds/TypeSelect";
import { YearSelect } from "@/components/ds/YearSelect";

const ALL = "all";
const HOUSES: House[] = ["camara", "senado"];

function ValueSelect({ label, allLabel, options, value, onChange }: {
  label: string; allLabel: string; options: string[]; value: string | undefined; onChange: (v: string | undefined) => void;
}) {
  return (
    <Select value={value ?? ALL} onValueChange={(v) => onChange(v === ALL ? undefined : v)}>
      <SelectTrigger aria-label={label} className="min-h-11 min-w-40">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{allLabel}</SelectItem>
        {options.map((o) => (
          <SelectItem key={o} value={o}>{o}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** "Valor mínimo (R$)": applied on Enter or when the field loses focus, so typing never fires a request per digit. */
function MinimumValue({ value, onChange }: { value: number | undefined; onChange: (v: number | undefined) => void }) {
  const [text, setText] = useState(value === undefined ? "" : String(value));
  useEffect(() => setText(value === undefined ? "" : String(value)), [value]);
  function commit() {
    const n = text.trim() === "" ? undefined : Number(text);
    const next = n !== undefined && Number.isFinite(n) && n >= 0 ? n : undefined;
    if (next !== value) onChange(next);
    else setText(value === undefined ? "" : String(value));
  }
  return (
    <label className="flex flex-col gap-1">
      <span className="text-label text-muted-foreground">Valor mínimo (R$)</span>
      <input
        type="number"
        inputMode="numeric"
        min={0}
        step={1000}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit();
        }}
        className="min-h-11 w-44 rounded-md border border-rule bg-surface px-3 font-mono tabular-nums text-ink"
      />
    </label>
  );
}

/**
 * The filters of one indicator: only the ones its API supports (`indicator.filters`) are shown. The values
 * live in the URL (the page owns them), so a filtered list is a shareable link.
 */
export function IndicatorFilters({ indicator, filters, years, onChange, onClear }: {
  indicator: IndicatorSummary;
  filters: Filters;
  years: number[];
  onChange: (next: Filters) => void;
  onClear: () => void;
}) {
  const has = (name: string) => indicator.filters.includes(name);
  const set = <K extends keyof Filters>(key: K, value: Filters[K] | undefined) => {
    const next = { ...filters };
    if (value === undefined) delete next[key];
    else next[key] = value as Filters[K];
    onChange(next);
  };
  const kinds = authorKindOptions(indicator.code);
  const active = Object.keys(filters).length > 0;

  return (
    <div role="group" aria-label="Filtros do indicador" className="flex flex-wrap items-end gap-3">
      {has("legal_nature_group") && (
        <TypeSelect
          label="Natureza jurídica"
          allLabel="Todas as naturezas"
          options={LEGAL_NATURE_GROUPS.map((g) => ({ value: g, label: legalNatureGroupLabel(g) }))}
          value={filters.legal_nature_group}
          onChange={(v) => set("legal_nature_group", v as Filters["legal_nature_group"])}
        />
      )}
      {has("author_kind") && kinds.length > 1 && (
        <TypeSelect
          label="Tipo de autor"
          allLabel="Todos os tipos de autor"
          options={kinds.map((k) => ({ value: k, label: AUTHOR_KIND_FILTER_LABELS[k] }))}
          value={filters.author_kind}
          onChange={(v) => set("author_kind", v as Filters["author_kind"])}
        />
      )}
      {has("house") && (
        <TypeSelect
          label="Casa"
          allLabel="Todas as casas"
          options={HOUSES.map((h) => ({ value: h, label: houseLabel(h) }))}
          value={filters.house}
          onChange={(v) => set("house", v as House | undefined)}
        />
      )}
      {has("uf") && (
        <ValueSelect label="UF" allLabel="Todas as UFs" options={STATES} value={filters.uf} onChange={(v) => set("uf", v)} />
      )}
      {has("party") && (
        <ValueSelect label="Partido" allLabel="Todos os partidos" options={PARTIES} value={filters.party} onChange={(v) => set("party", v)} />
      )}
      {has("year") && years.length > 0 && (
        <YearSelect label="Ano" years={years} value={filters.year} onChange={(y) => set("year", y)} />
      )}
      {has("min_brl") && <MinimumValue value={filters.min_brl} onChange={(v) => set("min_brl", v)} />}
      {active && (
        <button type="button" className="text-label min-h-11 font-bold text-ink underline" onClick={onClear}>
          Limpar filtros
        </button>
      )}
    </div>
  );
}
