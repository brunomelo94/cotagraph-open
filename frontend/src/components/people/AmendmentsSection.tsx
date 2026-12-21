import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Amendment, PaginatedAmendments } from "@/api/types";
import {
  fetchAmendments,
  ownerKey,
  useAmendmentSummary,
  type AmendmentOwner,
} from "@/hooks/useAmendmentSummary";
import { amendmentHref, amendmentTypeLabel, beneficiaryHref, houseShortLabel } from "@/lib/labels";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { Pagination } from "@/components/ds/Pagination";
import { QueryState } from "@/components/ds/QueryState";
import { Section } from "@/components/ds/Section";
import { TypeSelect } from "@/components/ds/TypeSelect";
import { YearSelect } from "@/components/ds/YearSelect";

const PAGE_SIZE = 50;

type Row = Amendment & { key: string };

/**
 * The amendments table of a person or an author, with year and (v2) type filters. Every filter option
 * derives from the owner's own loaded rows (`useAmendmentSummary`): no hard-coded year or type list.
 * Legacy rows have no type, so the type filter and column only appear when the API sends types.
 */
export function AmendmentsSection({ owner, caption }: { owner: AmendmentOwner; caption: string }) {
  const [page, setPage] = useState(0);
  const [year, setYear] = useState<number | undefined>(undefined);
  const [type, setType] = useState<string | undefined>(undefined);
  const key = ownerKey(owner);

  // The page stays mounted across person → person navigations: a lingering filter or page of the
  // previous owner would request an out-of-range offset or a filter that looks valid for the new one.
  useEffect(() => {
    setPage(0);
    setYear(undefined);
    setType(undefined);
  }, [key]);

  const summary = useAmendmentSummary(owner);
  const years = summary.data?.years ?? [];
  const typeOptions = useMemo(
    () => (summary.data?.types ?? []).map((t) => ({ value: t.type, label: amendmentTypeLabel(t.type) })),
    [summary.data],
  );

  const query = useQuery<PaginatedAmendments>({
    queryKey: ["amendments", key, year, type, page],
    queryFn: () => fetchAmendments(owner, { year, type, limit: PAGE_SIZE, offset: page * PAGE_SIZE }),
  });

  const rows: Row[] = (query.data?.items ?? []).map((a, i) => ({ ...a, key: `${a.amendment_code}-${a.supplier_id ?? ""}-${a.year}-${i}` }));
  const hasTypes = rows.some((r) => r.type) || typeOptions.length > 0;
  const hasConvenios = hasTypes && rows.some((r) => (r.convenio_count ?? 0) > 0);
  const showHouse = new Set(rows.map((r) => r.house).filter(Boolean)).size > 1;

  const columns: Column<Row>[] = [
    ...(hasTypes
      ? ([
          { id: "code", header: "Emenda", kind: "link", value: (r) => r.amendment_code, href: (r) => amendmentHref(r.amendment_code) },
          { id: "type", header: "Tipo", kind: "text", value: (r) => (r.type ? amendmentTypeLabel(r.type) : null) },
        ] as Column<Row>[])
      : []),
    ...(showHouse
      ? ([{ id: "house", header: "Casa", kind: "text", value: (r) => (r.house ? houseShortLabel(r.house) : null) }] as Column<Row>[])
      : []),
    {
      id: "beneficiary",
      header: "Beneficiário",
      kind: "link",
      value: (r) => r.beneficiary_name,
      href: (r) => beneficiaryHref(r),
    },
    { id: "cnpj", header: "CNPJ", kind: "cnpj", value: (r) => r.beneficiary_cnpj },
    { id: "year", header: "Ano", kind: "text", value: (r) => (r.year ? String(r.year) : null) },
    { id: "amount", header: "Valor", kind: "money", value: (r) => r.amount_brl },
    // Convênios of the whole amendment (ADR-023): shown only when some row has them; the page lists them.
    ...(hasConvenios
      ? ([
          { id: "convenios", header: "Convênios", kind: "number", value: (r) => (r.convenio_count ? r.convenio_count : null) },
        ] as Column<Row>[])
      : []),
  ];

  return (
    <Section
      title="Emendas"
      actions={
        <>
          {typeOptions.length > 1 && (
            <TypeSelect
              label="Tipo de emenda"
              options={typeOptions}
              value={type}
              onChange={(t) => {
                setType(t);
                setPage(0);
              }}
            />
          )}
          <YearSelect
            label="Ano das emendas"
            years={years}
            value={year}
            onChange={(y) => {
              setYear(y);
              setPage(0);
            }}
          />
        </>
      }
    >
      <QueryState
        query={query}
        notFoundTitle="Emendas não encontradas"
        notFoundLevel="section"
        isEmpty={(d) => d.items.length === 0}
        emptyMessage={
          year !== undefined || type !== undefined
            ? "Nenhuma emenda para os filtros escolhidos."
            : "Nenhuma emenda registrada."
        }
      >
        {(data) => (
          <>
            <DataTable caption={caption} rowKey={(r) => r.key} rows={rows} columns={columns} />
            <Pagination page={page} pageCount={Math.ceil(data.total / PAGE_SIZE)} onPageChange={setPage} />
          </>
        )}
      </QueryState>
    </Section>
  );
}
