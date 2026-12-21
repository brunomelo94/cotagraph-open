import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import type { IndicatorCatalogue, IndicatorFilters as Filters, IndicatorPage, IndicatorSummary } from "@/api/types";
import { useDataSource } from "@/hooks/useDataSource";
import {
  filtersSummary,
  filtersToSearchParams,
  indicatorYears,
  CSV_LIST_LABEL,
  DOWNLOAD_HELP,
  XLSX_LIST_LABEL,
  listCsvUrl,
  listReadmeUrl,
  listXlsxUrl,
  parseIndicatorFilters,
} from "@/lib/indicators";
import { formatNumber } from "@/utils/format";
import { DataProfileNote } from "@/components/ds/DataProfileNote";
import { PageHeader } from "@/components/ds/PageHeader";
import { Pagination } from "@/components/ds/Pagination";
import { QueryState } from "@/components/ds/QueryState";
import { Section } from "@/components/ds/Section";
import { DownloadButton } from "@/components/indicators/DownloadButton";
import { IndicatorFilters } from "@/components/indicators/IndicatorFilters";
import { IndicatorDetail, IndicatorPicker } from "@/components/indicators/IndicatorPicker";
import { IndicatorScatter } from "@/components/indicators/IndicatorScatter";
import { IndicatorTable } from "@/components/indicators/IndicatorTable";
import { MethodologyBanner } from "@/components/indicators/MethodologyBanner";

const PAGE_SIZE = 50;

/**
 * What the list download holds, before the click: the row count and the filters in use. The CSV is a plain
 * table; its LEIA-ME (filters, sources, load dates, disclaimer) is offered next to it and readable here.
 * Both buttons are keyed by the filters, so a change of filter drops the previous "Arquivo baixado" message.
 */
function DownloadPanel({ code, filters, filterKey, total, counting }: {
  code: string;
  filters: Filters;
  filterKey: string;
  total: number | undefined;
  counting: boolean;
}) {
  const [readmeOpen, setReadmeOpen] = useState(false);
  const readme = useQuery<string>({
    queryKey: ["indicator-readme", code, filterKey],
    queryFn: () => api.indicators.readme(code, filters),
    enabled: readmeOpen,
  });
  const empty = total === 0;
  return (
    <div data-testid="download-panel" className="flex flex-col gap-3 rounded-md border border-rule p-4">
      <p data-testid="download-summary" className="text-body">
        {counting || total === undefined
          ? "Contando as linhas do arquivo…"
          : empty
            ? "Nenhuma linha para baixar com os filtros escolhidos."
            : `O arquivo traz ${total === 1 ? "a única linha" : `todas as ${formatNumber(total)} linhas`} dos filtros escolhidos (${filtersSummary(code, filters)}), não só a página visível.`}
      </p>
      <div className="flex flex-wrap items-start gap-x-6 gap-y-2">
        <DownloadButton
          key={`xlsx-${filterKey}`}
          testId="download-list-xlsx"
          path={listXlsxUrl(code, filters)}
          label={XLSX_LIST_LABEL}
          fallbackName={`cotagraph_${code}.xlsx`}
          disabled={empty}
        />
        <DownloadButton
          key={`csv-${filterKey}`}
          testId="download-list"
          variant="link"
          path={listCsvUrl(code, filters)}
          label={CSV_LIST_LABEL}
          fallbackName={`cotagraph_${code}.csv`}
          disabled={empty}
        />
        <DownloadButton
          key={`readme-${filterKey}`}
          testId="download-list-readme"
          variant="link"
          path={listReadmeUrl(code, filters)}
          label="Baixar LEIA-ME (.txt)"
          fallbackName={`cotagraph_${code}_LEIA-ME.txt`}
        />
      </div>
      <p data-testid="download-help" className="max-w-prose text-caption">{DOWNLOAD_HELP}</p>
      <details onToggle={(e) => setReadmeOpen(e.currentTarget.open)} data-testid="readme-details">
        <summary className="min-h-11 cursor-pointer py-2 font-bold text-ink">
          Ver o LEIA-ME deste arquivo (filtros, fontes e aviso legal)
        </summary>
        {readmeOpen && (
          <QueryState query={readme} notFoundTitle="LEIA-ME não encontrado" notFoundLevel="section">
            {(text) => (
              <pre data-testid="readme-text" className="max-w-full overflow-x-auto whitespace-pre-wrap break-words rounded-md bg-surface p-3 text-caption">
                {text}
              </pre>
            )}
          </QueryState>
        )}
      </details>
    </div>
  );
}

/** One indicator: how it is calculated, its filters (in the URL), the table and the CSV downloads. */
function IndicatorWorkspace({ indicator }: { indicator: IndicatorSummary }) {
  const { profile } = useDataSource();
  const [searchParams, setSearchParams] = useSearchParams();
  const filters = parseIndicatorFilters(searchParams, indicator.filters);
  const filterKey = filtersToSearchParams(filters).toString();
  const [page, setPage] = useState(0);
  // A new indicator or filter starts at the first page.
  useEffect(() => setPage(0), [indicator.code, filterKey]);

  const query = useQuery<IndicatorPage>({
    queryKey: ["indicator", indicator.code, filterKey, page],
    queryFn: () => api.indicators.list(indicator.code, filters, { limit: PAGE_SIZE, offset: page * PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });

  const needsChartPage = !!query.data && !query.isPlaceholderData && (query.data.total > PAGE_SIZE || page > 0);
  const chartQuery = useQuery<IndicatorPage>({
    queryKey: ["indicator-chart", indicator.code, filterKey],
    queryFn: () => api.indicators.list(indicator.code, filters, { limit: 200, offset: 0 }),
    enabled: needsChartPage,
    placeholderData: keepPreviousData,
  });

  function setFilters(next: Filters) {
    setSearchParams(() => {
      const sp = filtersToSearchParams(next);
      sp.set("i", indicator.code);
      return sp;
    });
  }

  return (
    <>
      <Section title={indicator.title} id="indicador">
        <IndicatorDetail indicator={indicator} />
      </Section>

      <Section title="Resultados" id="resultados">
        <IndicatorFilters
          indicator={indicator}
          filters={filters}
          years={indicatorYears(indicator.sources, profile)}
          onChange={setFilters}
          onClear={() => setFilters({})}
        />
        <DownloadPanel
          code={indicator.code}
          filters={filters}
          filterKey={filterKey}
          total={query.data && !query.isPlaceholderData ? query.data.total : undefined}
          counting={query.isPending || query.isPlaceholderData}
        />
        <QueryState
          query={query}
          notFoundTitle="Indicador não encontrado"
          notFoundLevel="section"
          isEmpty={(d) => d.items.length === 0}
          emptyMessage={
            Object.keys(filters).length > 0
              ? "Nenhum resultado para os filtros escolhidos."
              : "Nenhuma linha neste indicador nos dados carregados."
          }
        >
          {(data) => {
            const chartRows = needsChartPage ? (chartQuery.data?.items ?? data.items) : data.items;
            return (
              <div className="flex flex-col gap-4">
                <IndicatorScatter
                  indicator={indicator}
                  rows={chartRows}
                  total={data.total}
                  loading={needsChartPage && chartQuery.isPending}
                />
                <p data-testid="indicator-total" aria-live="polite" className="text-label text-muted-foreground">
                  {formatNumber(data.total)} {data.total === 1 ? "linha" : "linhas"}
                </p>
                <IndicatorTable code={indicator.code} title={indicator.title} hasYear={indicator.has_year} rows={data.items} />
                <Pagination page={page} pageCount={Math.ceil(data.total / PAGE_SIZE)} onPageChange={setPage} />
              </div>
            );
          }}
        </QueryState>
      </Section>
    </>
  );
}

function Catalogue({ catalogue }: { catalogue: IndicatorCatalogue }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const requested = searchParams.get("i");
  const indicator = catalogue.indicators.find((i) => i.code === requested) ?? catalogue.indicators[0];

  function select(code: string) {
    const next = catalogue.indicators.find((i) => i.code === code);
    if (!next) return;
    // Keep the filters the new indicator also has; drop the rest (the API refuses a filter it lacks).
    const kept = filtersToSearchParams(parseIndicatorFilters(searchParams, next.filters));
    kept.set("i", code);
    setSearchParams(kept);
  }

  return (
    <>
      <Section title="Indicadores" id="indicadores">
        <IndicatorPicker indicators={catalogue.indicators} selected={indicator.code} onSelect={select} />
      </Section>
      <IndicatorWorkspace key={indicator.code} indicator={indicator} />
    </>
  );
}

/**
 * `/indicadores` — "Indicadores de Concentração e Recorrência" (journalism plan A7, CC-5 option A, ADR-024, ADR-026, ADR-027):
 * nine statistical patterns in public data, with legal-nature and other filters, Excel (primary) and CSV downloads (clean tables)
 * with a LEIA-ME that carries their sources and the mandatory methodological disclaimer. The disclaimer is part of the page and cannot
 * be dismissed; nothing here calls anyone's payments anything but a pattern.
 */
export function Indicators() {
  const { profile } = useDataSource();
  const query = useQuery<IndicatorCatalogue>({
    queryKey: ["indicators", "catalogue"],
    queryFn: () => api.indicators.catalogue(),
  });

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      <PageHeader label="Auditoria cívica" title="Indicadores de Concentração e Recorrência" />
      <MethodologyBanner />
      <p className="max-w-3xl text-body">
        Listas de padrões estatísticos calculados sobre pagamentos públicos de emendas parlamentares e da cota
        parlamentar. Cada lista mostra o critério usado e os valores mínimos, e pode ser baixada em CSV, com um arquivo
        LEIA-ME ao lado (filtros, fontes, datas de carga e aviso legal).
      </p>
      <DataProfileNote profile={profile} scope="data" />
      <QueryState query={query} notFoundTitle="Indicadores não disponíveis" notFoundLevel="section">
        {(catalogue) => <Catalogue catalogue={catalogue} />}
      </QueryState>
    </div>
  );
}
