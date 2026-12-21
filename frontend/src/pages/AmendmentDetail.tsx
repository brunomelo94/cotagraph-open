import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { AmendmentBeneficiary, AmendmentDetail as IAmendmentDetail, ConvenioItem, DeputyDetail, YearTotal } from "@/api/types";
import { useDataSource } from "@/hooks/useDataSource";
import {
  amendmentTypeLabel,
  authorHref,
  authorKindLabel,
  convenenteHref,
  EXTERNAL_LINK_LABELS,
  isAmendmentCode,
  roleLabel,
  supplierHref,
} from "@/lib/labels";
import { formatIsoDate, formatNumber, partyUf } from "@/utils/format";
import { Avatar } from "@/components/ds/Avatar";
import { Badge } from "@/components/ds/Badge";
import { DataProfileNote } from "@/components/ds/DataProfileNote";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { ExternalLink } from "@/components/ds/ExternalLink";
import { Money } from "@/components/ds/Money";
import { NotFoundState } from "@/components/ds/NotFoundState";
import { PageHeader } from "@/components/ds/PageHeader";
import { QueryState } from "@/components/ds/QueryState";
import { Section } from "@/components/ds/Section";
import { StatTile } from "@/components/ds/StatTile";
import { AmendmentFlowChart } from "@/components/amendments/AmendmentFlowChart";

/** "2099-03-01" → "03/2099" (a payment month). */
function formatMonth(iso: string | null): string {
  const m = iso ? /^(\d{4})-(\d{2})/.exec(iso) : null;
  return m ? `${m[2]}/${m[1]}` : "—";
}

function periodLabel(first: string | null, last: string | null): string {
  if (!first) return "—";
  return first === last || !last ? formatMonth(first) : `${formatMonth(first)} – ${formatMonth(last)}`;
}

const beneficiaryColumns = (withPortal: boolean): Column<AmendmentBeneficiary>[] => [
  {
    id: "name",
    header: "Beneficiário",
    kind: "link",
    value: (r) => r.name,
    href: (r) => supplierHref({ cnpj: r.cnpj, supplier_id: r.supplier_id, kind: r.kind }),
  },
  { id: "cnpj", header: "CNPJ", kind: "cnpj", value: (r) => r.cnpj },
  { id: "total", header: "Total pago", kind: "money", value: (r) => r.total_brl },
  { id: "count", header: "Pagamentos", kind: "number", value: (r) => r.payment_count },
  ...(withPortal
    ? ([
        {
          id: "portal",
          header: "Portal da Transparência",
          kind: "external",
          linkLabel: EXTERNAL_LINK_LABELS.portalLegalEntity,
          value: (r) => r.links.portal,
        },
      ] as Column<AmendmentBeneficiary>[])
    : []),
];

const convenioColumns: Column<ConvenioItem>[] = [
  { id: "number", header: "Convênio", kind: "text", value: (r) => r.convenio_number },
  { id: "object", header: "Objeto", kind: "text", value: (r) => r.object_description },
  {
    id: "convenente",
    header: "Convenente",
    kind: "link",
    value: (r) => r.convenente_name,
    href: (r) => convenenteHref(r.convenente_entity_id),
  },
  { id: "published", header: "Publicação", kind: "text", value: (r) => (r.published_date ? formatIsoDate(r.published_date) : null) },
  { id: "type", header: "Tipo", kind: "text", value: (r) => amendmentTypeLabel(r.type) },
  { id: "value", header: "Valor do convênio (valor pactuado, não é pagamento)", kind: "money", value: (r) => r.value_brl },
  { id: "portal", header: "Portal da Transparência", kind: "external", linkLabel: EXTERNAL_LINK_LABELS.portalConvenio, value: (r) => r.links.portal },
  { id: "transferegov", header: "TransfereGov", kind: "external", linkLabel: EXTERNAL_LINK_LABELS.transferegovConvenio, value: (r) => r.links.transferegov },
];

const yearColumns: Column<YearTotal>[] = [
  { id: "year", header: "Ano do pagamento", kind: "text", value: (r) => String(r.year) },
  { id: "total", header: "Total pago", kind: "money", value: (r) => r.total_brl },
  { id: "count", header: "Pagamentos", kind: "number", value: (r) => r.payment_count },
];

/** The author of the amendment: a parliamentarian with the official photo (ADR-025), a collective author, or a pending code. */
function AuthorBlock({ amendment }: { amendment: IAmendmentDetail }) {
  const { author } = amendment;
  const person = useQuery<DeputyDetail>({
    queryKey: ["person", author.person_id],
    queryFn: () => api.people.get(author.person_id as number),
    enabled: author.person_id != null,
  });
  const href = author.person_id != null ? `/people/${author.person_id}` : authorHref(author.author_id);
  const p = person.data;
  const name = p?.name ?? author.name;
  const detail = p ? [roleLabel(p.role), partyUf(p.party, p.uf)].filter(Boolean).join(" · ") : authorKindLabel(author.kind);

  return (
    <div className="flex flex-col gap-2 rounded-md border border-rule bg-surface p-4">
      <span className="text-label text-muted-foreground">Autor da emenda</span>
      <div className="flex items-center gap-3">
        {author.person_id != null && <Avatar name={name} src={p?.photo_url} size="md" decorative />}
        <div className="flex min-w-0 flex-col">
          <Link to={href} className="font-bold text-amendment">
            {author.pending_identification ? "Autor pendente de identificação" : name}
          </Link>
          <span className="text-caption">{detail}</span>
        </div>
      </div>
      {author.pending_identification && (
        <div role="note" className="flex flex-col items-start gap-1">
          <Badge variant="warning">Não é uma pessoa</Badge>
          <p className="text-caption">Código de autor do SIOP ainda não associado a um parlamentar. Nome na fonte: {author.name}</p>
        </div>
      )}
    </div>
  );
}

function Attributes({ a }: { a: IAmendmentDetail }) {
  const items: [string, string | number | null][] = [
    ["Tipo", amendmentTypeLabel(a.type)],
    ["Ano da emenda", a.year],
    ["Número", a.number],
    ["Função", a.function],
    ["Subfunção", a.subfunction],
    ["Localidade do gasto", a.locality],
  ];
  const shown = items.filter(([, v]) => v !== null && v !== "");
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-3 rounded-md border border-rule bg-surface p-4 sm:grid-cols-2 lg:grid-cols-3">
      {shown.map(([label, value]) => (
        <div key={label} className="flex min-w-0 flex-col gap-0.5">
          <dt className="text-label text-muted-foreground">{label}</dt>
          <dd className="text-body">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * `/emendas/:code` — one amendment (journalism plan A4, CC-3 option B): who sent it, who was paid, the
 * convênios linked to it and deep links to the official pages of the Portal da Transparência and
 * TransfereGov. The agreement value of a convênio is the valor pactuado, never a payment, and stays out
 * of every total on the page (ADR-023 §1).
 */
export function AmendmentDetail() {
  const { code } = useParams<{ code: string }>();
  const { profile } = useDataSource();
  const valid = isAmendmentCode(code);
  const query = useQuery<IAmendmentDetail>({
    queryKey: ["amendment", code],
    queryFn: () => api.amendments.get(code as string),
    enabled: valid,
  });

  const notFoundLinks = (
    <>
      <Link to="/people" className="font-bold text-ink underline">
        Ver todos os parlamentares
      </Link>
      <span>ou use a busca no topo da página.</span>
    </>
  );

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      {!valid ? (
        <NotFoundState title="Emenda não encontrada" links={notFoundLinks} />
      ) : (
        <QueryState query={query} notFoundTitle="Emenda não encontrada" notFoundLinks={notFoundLinks}>
          {(a) => (
            <>
              <PageHeader
                label={`Ficha · Emenda · ${amendmentTypeLabel(a.type)}`}
                title={`Emenda ${a.code}`}
                meta={`Ano ${a.year}`}
                actions={
                  <ExternalLink href={a.links.portal_amendment} variant="button">
                    {EXTERNAL_LINK_LABELS.portalAmendment}
                  </ExternalLink>
                }
              />

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <StatTile
                  label="Total pago"
                  tone="amendment"
                  value={<Money value={a.totals.total_brl} />}
                  note="pagamentos líquidos; não inclui o valor dos convênios"
                />
                <StatTile label="Pagamentos" value={formatNumber(a.totals.payment_count)} note="lançamentos de pagamento" />
                <StatTile label="Período" value={periodLabel(a.totals.first_month, a.totals.last_month)} note="meses com pagamento" />
                <StatTile label="Convênios" value={formatNumber(a.convenios.length)} note="vinculados a esta emenda" />
              </div>
              <DataProfileNote profile={profile} scope="data" />

              <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
                <AuthorBlock amendment={a} />
                <div className="lg:col-span-2">
                  <Attributes a={a} />
                </div>
              </div>

              <AmendmentFlowChart amendment={a} />

              <Section title="Convênios vinculados" id="convenios">
                <p className="text-caption">
                  O valor do convênio é o valor pactuado entre as partes: não é pagamento e não entra nos totais desta página.
                  Os links levam às páginas oficiais, que abrem em nova aba.
                </p>
                {a.convenios.length === 0 ? (
                  <p className="py-2 text-body text-muted-foreground">
                    Nenhum convênio vinculado a esta emenda (emendas Pix e transferências fundo a fundo não usam convênio).
                  </p>
                ) : (
                  <DataTable
                    caption="Convênios vinculados à emenda"
                    columns={convenioColumns}
                    rows={a.convenios}
                    rowKey={(r) => `${r.convenio_number}-${r.type}-${r.convenente_name}-${r.published_date ?? ""}`}
                  />
                )}
              </Section>

              <Section title="Beneficiários" id="beneficiarios">
                {a.beneficiaries.length === 0 ? (
                  <p className="py-2 text-body text-muted-foreground">Nenhum pagamento registrado para esta emenda.</p>
                ) : (
                  <DataTable
                    caption="Beneficiários da emenda"
                    columns={beneficiaryColumns(a.beneficiaries.some((b) => b.links.portal))}
                    rows={a.beneficiaries}
                    rowKey={(r) => String(r.supplier_id)}
                  />
                )}
              </Section>

              {a.totals.by_year.length > 1 && (
                <Section title="Pagamentos por ano" id="por-ano">
                  <DataTable caption="Pagamentos da emenda por ano" columns={yearColumns} rows={a.totals.by_year} rowKey={(r) => String(r.year)} />
                </Section>
              )}
            </>
          )}
        </QueryState>
      )}
    </div>
  );
}
