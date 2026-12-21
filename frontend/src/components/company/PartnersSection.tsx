import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/api/client";
import type { Partner, PartnersResponse } from "@/api/types";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { Pagination } from "@/components/ds/Pagination";
import { QueryState } from "@/components/ds/QueryState";
import { Section } from "@/components/ds/Section";
import { PARTNER_DOCUMENT_NOTE, PARTNER_EMPTY_STATE, partnerKindLabel, REGISTRY_COPY } from "@/lib/labels";
import { formatIsoDate, formatPartnerDocument } from "@/utils/format";

const PAGE_SIZE = 50;

const COLUMNS: Column<Partner>[] = [
  { id: "name", header: REGISTRY_COPY.colName, kind: "text", value: (r) => r.name },
  { id: "kind", header: REGISTRY_COPY.colKind, kind: "text", value: (r) => partnerKindLabel(r.kind) },
  { id: "qualification", header: REGISTRY_COPY.colQualification, kind: "text", value: (r) => r.qualification },
  { id: "entry", header: REGISTRY_COPY.colEntry, kind: "text", value: (r) => (r.entry_date ? formatIsoDate(r.entry_date) : null) },
  {
    id: "document",
    header: REGISTRY_COPY.colDocument,
    kind: "text",
    value: (r) => formatPartnerDocument(r.kind, r.document),
    render: (r) => <span className="font-mono tabular-nums">{formatPartnerDocument(r.kind, r.document)}</span>,
  },
];

function partnerKey(p: Partner, i: number): string {
  return `${p.kind}-${p.name}-${p.entry_date ?? ""}-${i}`;
}

/**
 * "Quadro societário (QSA)" (journalism plan B2, ADR-028 §6): the partners as the Receita Federal publishes
 * them. A natural person's document is the Receita's own mask (Q1 option A), shown with a note that says so;
 * nothing links a partner to a person (Q2 option A).
 */
export function PartnersSection({ by, resetKey }: { by: { cnpj?: string; supplierId?: number }; resetKey: string }) {
  const [page, setPage] = useState(0);
  useEffect(() => setPage(0), [resetKey]);
  const query = useQuery<PartnersResponse>({
    queryKey: ["company-partners", resetKey, page],
    queryFn: () => {
      const paging = { limit: PAGE_SIZE, offset: page * PAGE_SIZE };
      return by.cnpj ? api.companies.partners(by.cnpj, paging) : api.suppliers.partners(by.supplierId as number, paging);
    },
  });

  return (
    <Section id="qsa" title={REGISTRY_COPY.partnersTitle}>
      <p className="text-caption">{REGISTRY_COPY.partnersIntro}</p>
      <QueryState query={query} notFoundTitle="Sócios não encontrados" notFoundLevel="section" isEmpty={(d) => d.total === 0} emptyMessage={PARTNER_EMPTY_STATE}>
        {(partners) => (
          <>
            <DataTable caption={REGISTRY_COPY.partnersCaption} columns={COLUMNS} rows={partners.items} rowKey={(r) => partnerKey(r, partners.items.indexOf(r))} />
            {partners.items.some((p) => p.kind !== "legal_entity" && p.document) && (
              <p role="note" className="text-caption">{PARTNER_DOCUMENT_NOTE(partners.snapshot)}</p>
            )}
            <Pagination page={page} pageCount={Math.ceil(partners.total / PAGE_SIZE)} onPageChange={setPage} />
          </>
        )}
      </QueryState>
    </Section>
  );
}
