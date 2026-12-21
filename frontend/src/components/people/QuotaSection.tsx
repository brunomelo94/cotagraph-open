// frontend/src/components/people/QuotaSection.tsx
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { DeputyCeapData } from "@/api/types";
import { useDataSource } from "@/hooks/useDataSource";
import { quotaYears } from "@/lib/dataProfile";
import { houseLabel, houseShortLabel, supplierHref } from "@/lib/labels";
import { sentenceCase } from "@/utils/format";
import { Section } from "@/components/ds/Section";
import { YearSelect } from "@/components/ds/YearSelect";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ds/Tabs";
import { BarList } from "@/components/ds/BarList";
import { DataTable } from "@/components/ds/DataTable";

/** A person, by v2 person id or legacy Câmara id (the legacy `/deputies/{id}/ceap` alias answers under both sources). */
export type QuotaOwner = { personId?: number | null; camaraId?: number | null };

function useQuota(owner: QuotaOwner, year?: number) {
  const id = owner.personId ?? owner.camaraId;
  return useQuery<DeputyCeapData>({
    queryKey: ["quota", owner.personId != null ? "person" : "deputy", id, year],
    queryFn: () =>
      owner.personId != null
        ? api.people.quota(owner.personId, { year })
        : api.deputies.ceap(owner.camaraId as number, { year }),
    enabled: id != null && !Number.isNaN(id),
    staleTime: 60_000,
  });
}

/**
 * "Cota parlamentar": one líquido total (refunds netted, CC-3) by category and supplier, plus a house
 * breakdown when the person held mandates in both houses. The year filter lists the years the data
 * profile says are loaded.
 */
export function QuotaSection({ owner }: { owner: QuotaOwner }) {
  const [year, setYear] = useState<number | undefined>(undefined);
  const { profile } = useDataSource();
  const ownerKey = `${owner.personId ?? ""}-${owner.camaraId ?? ""}`;

  // Stays mounted across person → person navigations: reset the filter of the previous person.
  useEffect(() => setYear(undefined), [ownerKey]);

  // Data for the selected year drives the list/table.
  const { data } = useQuota(owner, year);
  // "All years" total gates whether the section renders at all, so switching to
  // a year with no spending shows an empty state instead of hiding the filter.
  // When year is undefined this reuses the same query (React Query dedupes).
  const { data: allYears } = useQuota(owner, undefined);

  if (!allYears || allYears.total_brl === 0) return null;

  const hasYearData = !!data && data.total_brl !== 0;
  const houses = new Set((data?.by_category ?? []).map((c) => c.house).filter(Boolean));
  const multiHouse = houses.size > 1;

  return (
    <Section
      title="Cota parlamentar por categoria"
      actions={<YearSelect label="Ano da cota parlamentar" years={quotaYears(profile)} value={year} onChange={setYear} />}
    >
      {!hasYearData ? (
        <p className="py-6 text-body text-muted-foreground">Sem gastos da cota parlamentar registrados neste ano.</p>
      ) : (
        <Tabs defaultValue="categoria">
          <TabsList aria-label="Visão da cota parlamentar">
            <TabsTrigger value="categoria">Por categoria</TabsTrigger>
            <TabsTrigger value="fornecedores">Fornecedores</TabsTrigger>
            {(data.by_house?.length ?? 0) > 1 && <TabsTrigger value="casa">Por casa</TabsTrigger>}
          </TabsList>
          <TabsContent value="categoria">
            <BarList
              tone="ceap"
              items={data.by_category
                .filter((c) => c.total_brl > 0)
                .map((c) => ({
                  key: `${c.house ?? ""}-${c.category ?? ""}`,
                  label: `${c.category ? sentenceCase(c.category) : "Sem categoria"}${multiHouse && c.house ? ` · ${houseShortLabel(c.house)}` : ""}`,
                  value: c.total_brl,
                }))}
            />
          </TabsContent>
          <TabsContent value="fornecedores">
            <DataTable
              caption="Principais fornecedores da cota parlamentar"
              rowKey={(s) => String(s.supplier_id ?? s.cnpj ?? `sem-cnpj-${s.name}`)}
              rows={data.top_suppliers}
              columns={[
                {
                  id: "name",
                  header: "Fornecedor",
                  kind: "link",
                  value: (s) => s.name,
                  href: (s) => supplierHref(s),
                },
                { id: "cnpj", header: "CNPJ", kind: "cnpj", value: (s) => s.cnpj },
                { id: "count", header: "Despesas", kind: "number", value: (s) => s.count },
                { id: "total", header: "Total", kind: "money", value: (s) => s.total_brl },
              ]}
            />
          </TabsContent>
          {(data.by_house?.length ?? 0) > 1 && (
            <TabsContent value="casa">
              <BarList
                tone="ceap"
                items={(data.by_house ?? []).map((h) => ({ key: h.house, label: houseLabel(h.house), value: Math.max(h.total_brl, 0) }))}
              />
            </TabsContent>
          )}
        </Tabs>
      )}
      {/* Only v2 nets refunds (CC-3); the legacy loader drops every vlrLiquido <= 0 row, so the claim would be false. */}
      {profile && <p className="text-caption">Valores líquidos: estornos e reembolsos já descontados.</p>}
    </Section>
  );
}
