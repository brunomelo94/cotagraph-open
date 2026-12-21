import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/api/client";
import type { CompanyPayer, CompanyPayersResponse, CompanyProfile } from "@/api/types";
import { PartnersSection } from "@/components/company/PartnersSection";
import { RegistrySection } from "@/components/company/RegistrySection";
import { Badge } from "@/components/ds/Badge";
import { ChartCard, chartColors, chartTooltipProps } from "@/components/ds/ChartCard";
import { Cnpj } from "@/components/ds/Cnpj";
import { DataProfileNote } from "@/components/ds/DataProfileNote";
import { Avatar } from "@/components/ds/Avatar";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { Money } from "@/components/ds/Money";
import { PageHeader } from "@/components/ds/PageHeader";
import { Pagination } from "@/components/ds/Pagination";
import { NotFoundState } from "@/components/ds/NotFoundState";
import { QueryState } from "@/components/ds/QueryState";
import { Section } from "@/components/ds/Section";
import { StatTile } from "@/components/ds/StatTile";
import { useDataSource } from "@/hooks/useDataSource";
import { useTheme } from "@/theme/theme";
import { isValidId } from "@/lib/ids";
import { authorKindLabel, payerHref, roleLabel, supplierKindLabel } from "@/lib/labels";
import { formatCurrency, partyUf } from "@/utils/format";

const PAGE_SIZE = 50;

/** What a payer is: a person's current role, a non-person author, or a quota holder label without mandate. */
function payerTypeLabel(p: CompanyPayer): string {
  if (p.payer_type === "author") return authorKindLabel(p.author_kind);
  if (p.payer_type === "holder") return "Titular sem mandato";
  return roleLabel(p.role);
}

function payerColumns(withType: boolean): Column<CompanyPayer>[] {
  return [
    {
      id: "name",
      header: "Pagador",
      kind: "link",
      value: (r) => r.name,
      href: (r) => payerHref(r),
      // Only people have photos; other payers keep a blank slot so the names stay aligned.
      leading: (r) =>
        r.person_id != null ? (
          <Avatar name={r.name} src={r.photo_url} size="sm" decorative />
        ) : (
          <span aria-hidden className="size-8 shrink-0" />
        ),
    },
    ...(withType
      ? ([{ id: "type", header: "Tipo", kind: "text", value: (r) => payerTypeLabel(r) }] as Column<CompanyPayer>[])
      : []),
    {
      id: "party",
      header: "Partido-UF",
      kind: "text",
      value: (r) => partyUf(r.party, r.uf ?? r.state) || "—",
    },
    { id: "amendment", header: "Emendas", kind: "money", value: (r) => r.amendment_brl },
    { id: "ceap", header: "Cota", kind: "money", value: (r) => r.ceap_brl },
    { id: "total", header: "Total", kind: "money", value: (r) => r.total_brl },
  ];
}

function payerKey(p: CompanyPayer): string {
  return p.payer_type ? `${p.payer_type}-${p.entity_id ?? p.name}` : String(p.camara_id);
}

type YearRow = CompanyProfile["by_year"][number];

function yearColumns(showAmendment: boolean, showCeap: boolean): Column<YearRow>[] {
  const cols: Column<YearRow>[] = [{ id: "year", header: "Ano", kind: "text", value: (r) => String(r.year) }];
  if (showAmendment) cols.push({ id: "amendment", header: "Emendas", kind: "money", value: (r) => r.amendment_brl });
  if (showCeap) cols.push({ id: "ceap", header: "Cota", kind: "money", value: (r) => r.ceap_brl });
  cols.push({ id: "total", header: "Total", kind: "money", value: (r) => r.amendment_brl + r.ceap_brl });
  return cols;
}

function YearChart({ company }: { company: CompanyProfile }) {
  useTheme(); // re-render on theme change so chartColors() is fresh
  const c = chartColors();
  const showAmendment = company.by_year.some((y) => y.amendment_brl > 0);
  const showCeap = company.by_year.some((y) => y.ceap_brl > 0);
  if (!showAmendment && !showCeap) return null;
  return (
    <ChartCard
      title="Recebido por ano"
      sources="Fontes: SIOP / Portal da Transparência (emendas), Câmara dos Deputados e Senado Federal (cota parlamentar)."
      table={
        <DataTable
          caption="Recebido por ano"
          columns={yearColumns(showAmendment, showCeap)}
          rows={company.by_year}
          rowKey={(r) => String(r.year)}
        />
      }
    >
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={company.by_year}>
            <XAxis dataKey="year" stroke={c.muted} tick={{ fill: c.muted }} />
            <YAxis stroke={c.muted} tick={{ fill: c.muted }} tickFormatter={(v: number) => formatCurrency(v)} width={72} />
            <Tooltip {...chartTooltipProps()} />
            {showAmendment && <Bar dataKey="amendment_brl" name="Emendas" stackId="a" fill={c.amendment} />}
            {showCeap && <Bar dataKey="ceap_brl" name="Cota parlamentar" stackId="a" fill={c.ceap} />}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}

/** `/companies/:cnpj` — a supplier by its public CNPJ (stable URL under both read sources). */
export function CompanyDetail() {
  const { cnpj } = useParams<{ cnpj: string }>();
  return <SupplierPage by={{ cnpj }} />;
}

/** `/suppliers/:supplierId` — a supplier by id, for those without a CNPJ (a named airline, CC-2); v2 only. */
export function SupplierDetail() {
  const { supplierId } = useParams<{ supplierId: string }>();
  return <SupplierPage by={{ supplierId: Number(supplierId) }} />;
}

function SupplierPage({ by }: { by: { cnpj?: string; supplierId?: number } }) {
  const { profile } = useDataSource();
  const [page, setPage] = useState(0);
  const cnpj = by.cnpj;
  const supplierId = by.supplierId;
  const key = cnpj ?? `supplier-${supplierId}`;
  const keyed = !!cnpj || isValidId(supplierId as number);

  // The component stays mounted across /companies/:cnpj transitions (route
  // param changes, DOM doesn't remount), so a lingering page index from the
  // previous company would otherwise request an out-of-range offset.
  useEffect(() => {
    setPage(0);
  }, [key]);

  const companyQuery = useQuery<CompanyProfile>({
    queryKey: ["company", key],
    queryFn: () => (cnpj ? api.companies.get(cnpj) : api.suppliers.get(supplierId as number)),
    enabled: keyed,
  });
  const company = companyQuery.data;

  const payersQuery = useQuery<CompanyPayersResponse>({
    queryKey: ["company-payers", key, page],
    queryFn: () => {
      const paging = { limit: PAGE_SIZE, offset: page * PAGE_SIZE };
      return cnpj ? api.companies.payers(cnpj, paging) : api.suppliers.payers(supplierId as number, paging);
    },
    // Wait for the profile to load successfully first — a nonexistent
    // company (profile 404) shouldn't also fire a payers request whose
    // result would never be shown.
    enabled: keyed && !!company,
  });

  if (!keyed) {
    return (
      <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
        <NotFoundState title="Empresa não encontrada" />
      </div>
    );
  }

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      <QueryState
        query={companyQuery}
        notFoundTitle="Empresa não encontrada"
        notFoundLinks={<Link to="/people" className="font-bold text-amendment">Ver parlamentares</Link>}
      >
        {(co) => (
          <>
            <PageHeader
              label={`Ficha · ${supplierKindLabel(co.kind)}${co.cnpj ? " · CNPJ" : ""}`}
              title={co.name}
              meta={co.cnpj ? <Cnpj value={co.cnpj} /> : undefined}
              actions={
                co.in_graph === true ? (
                  <Link
                    to={`/graph/${co.entity_id}`}
                    className="inline-flex min-h-11 items-center rounded-md border border-ink px-4 text-body font-bold text-ink"
                  >
                    Ver no grafo
                  </Link>
                ) : undefined
              }
            />
            {co.payer_count > 1 && (
              <div>
                <Badge variant="neutral">Pago por {co.payer_count} pagadores</Badge>
              </div>
            )}
            {co.graph_eligible === false && (
              <p className="text-caption">
                Este fornecedor não aparece no grafo: é um intermediário de pagamento, um beneficiário
                não identificado ou uma pessoa física.
              </p>
            )}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <StatTile label="Total recebido" value={<Money value={co.total_brl} />} />
              {co.amendment_brl > 0 && <StatTile label="Emendas" tone="amendment" value={<Money value={co.amendment_brl} />} />}
              {co.ceap_brl > 0 && <StatTile label="Cota parlamentar" tone="ceap" value={<Money value={co.ceap_brl} />} />}
            </div>
            <DataProfileNote profile={profile} scope="data" />
            <YearChart company={co} />
            {co.registry && (
              <>
                <RegistrySection card={co.registry} />
                <PartnersSection by={{ cnpj, supplierId }} resetKey={key} />
              </>
            )}
            <Section title="Pagadores">
              <QueryState query={payersQuery} notFoundTitle="Pagadores não encontrados" notFoundLevel="section">
                {(payers) => (
                  <>
                    <DataTable
                      caption="Pagadores desta empresa"
                      columns={payerColumns(payers.items.some((r) => r.payer_type))}
                      rows={payers.items}
                      rowKey={payerKey}
                    />
                    <Pagination
                      page={page}
                      pageCount={Math.ceil(payers.total / PAGE_SIZE)}
                      onPageChange={setPage}
                    />
                  </>
                )}
              </QueryState>
            </Section>
          </>
        )}
      </QueryState>
    </div>
  );
}
